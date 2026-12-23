"""Optional exploration is bounded, recoverable and independent of reviewed B."""

from collections import Counter
from importlib.util import find_spec
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Barrier, Lock
import unittest
from unittest.mock import Mock, patch

from leanresearch import research
from leanresearch.journal import Journal


class _StudyCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.study = self.open(question="Forecast load")

    def open(self, **kw):
        return research.open("power", "load", root=self.root, **kw)


class ExplorationTests(_StudyCase):
    def test_graphless_direct_work_and_missing_extra(self):
        with patch.dict(sys.modules, {"langgraph": None, "langgraph.types": None}):
            with self.assertRaisesRegex(ImportError, "leanresearch"):
                self.study.explore([1, 2], run=int, key="grid", budget=2)
            self.assertEqual(self.study.entries(), [])
            self.assertEqual(self.study.experiment(4, run=int)["result"], 4)


@unittest.skipUnless(find_spec("langgraph"), "optional LangGraph dependency")
class DurableBatchTests(_StudyCase):
    def test_crash_after_saving_plan_without_dispatch_keeps_the_same_key(self):
        record = Journal.record

        def stop(journal, run_id, kind, label, data):
            record(journal, run_id, kind, label, data)
            raise SystemExit

        opts = dict(run=int, key="grid", budget=2)
        with patch.object(Journal, "record", stop), self.assertRaises(SystemExit):
            self.study.explore([1, 2], **opts)
        results = self.open().explore([1, 2], **opts)
        self.assertEqual([r["result"] for r in results], [1, 2])
        self.assertEqual(len(self.study.entries()), 3)

    def test_parallel_results_are_ordinary_evidence_in_input_order(self):
        gate, lock = Barrier(2, timeout=5), Lock()
        active = []
        calls = []

        def measure(item):
            with lock:
                active.append(item)
                calls.append(item)
                self.assertLessEqual(len(active), 2)
            gate.wait()
            with lock:
                active.remove(item)
            return {"score": item * 2}

        h = self.study.hypothesis("A trend", prediction="Longer lags cost more")
        opts = dict(run=measure, budget=4, key="grid", sources=[h["id"]], parallelism=2)
        jobs = [4, 1, 3, 2]
        trials = self.study.explore(jobs, **opts)
        self.assertEqual(self.open().explore(jobs, **opts), trials)
        self.assertCountEqual(calls, jobs)
        comparison = self.study.compare([row["id"] for row in trials])
        self.assertEqual([r["result"]["score"] for r in comparison], [8, 2, 6, 4])
        packet = self.study.review_packet(trials[0]["id"])
        self.assertIn(h, packet["entries"])
        self.assertEqual([r for r in packet["entries"] if r["kind"] == "experiment"], trials[:1])

    def test_only_the_failed_attempt_is_retried_and_budget_is_persistent(self):
        counts = Counter()

        def run(x):
            counts[x] += 1
            if x == 2 and counts[2] == 1:
                raise RuntimeError("try again")
            return x

        opts = dict(run=run, budget=3, parallelism=1, key="grid")
        with self.assertRaisesRegex(RuntimeError, "try again"):
            self.study.explore([1, 2], **opts)
        before = self.open().entries()
        self.assertEqual(
            Counter(r["status"] for r in before if r["kind"] == "experiment"), {"ok": 1, "error": 1}
        )
        for change in (dict(budget=4), dict(run=str)):
            with self.assertRaisesRegex(ValueError, "different"):
                self.open().explore([1, 2], **{**opts, **change})
        with self.assertRaisesRegex(ValueError, "different"):
            self.open().explore([2, 1], **opts)
        results = self.open().explore([1, 2], **opts)
        self.assertEqual(counts, {1: 1, 2: 2})
        self.assertEqual([r["result"] for r in results], [1, 2])
        self.assertIn(results[0], before)
        self.assertEqual(self.open().explore([1, 2], **opts), results)
        self.assertEqual(counts, {1: 1, 2: 2})

    def test_parallel_failure_preserves_work_from_the_same_wave(self):
        gate = Barrier(2, timeout=5)
        calls = []

        def run(x):
            calls.append(x)
            if calls.count(x) == 1:
                gate.wait()
                if x == 2:
                    raise RuntimeError("offline")
            return x

        opts = dict(run=run, budget=3, parallelism=2, key="grid")
        with self.assertRaisesRegex(RuntimeError, "offline"):
            self.study.explore([1, 2], **opts)
        results = self.open().explore([1, 2], **opts)
        self.assertEqual([r["result"] for r in results], [1, 2])
        self.assertCountEqual(calls, [1, 2, 2])

    def test_exhaustion_and_invalid_jobs_cannot_dispatch(self):
        run = Mock(side_effect=RuntimeError("fault"))
        opts = dict(run=run, budget=2, key="grid", parallelism=1)
        for changes in (
            dict(budget=1),
            dict(budget=True),
            dict(parallelism=0),
            dict(key=None),
            dict(sources=["unknown"]),
        ):
            with self.assertRaises(ValueError):
                self.study.explore([1, 2], **{**opts, **changes})
        for jobs in ([], "ab", [1, float("inf")]):
            with self.assertRaises(ValueError):
                self.study.explore(jobs, **opts)
        self.assertEqual(self.study.entries(), [])
        run.assert_not_called()
        with self.assertRaisesRegex(RuntimeError, "fault"):
            self.study.explore([1, 2], **opts)
        used = run.call_count
        with self.assertRaisesRegex(ValueError, "budget"):
            self.open().explore([1, 2], **opts)
        self.assertEqual(run.call_count, used)

    def test_process_stop_counts_against_the_limit_and_preserves_a_completed_sibling(self):
        script = """
import os, sys
from pathlib import Path
from leanresearch import research
study = research.open("power", "load", root=sys.argv[1])
def score(value):
    with (study.path / "calls").open("a") as out:
        print(value, file=out)
    if value == 2 and sys.argv[2] == "stop":
        os._exit(22)
    return value * 10
rows = study.explore([1, 2], run=score, budget=3, key="grid", parallelism=1)
assert [r['result'] for r in rows] == [10, 20]
"""
        for action, code in (("stop", 22), ("resume", 0), ("replay", 0)):
            p = subprocess.run(
                [sys.executable, "-c", script, str(self.root), action],
                capture_output=True,
                timeout=25,
            )
            self.assertEqual(p.returncode, code, p.stderr.decode())
        self.assertEqual((self.study.path / "calls").read_text().split(), ["1", "2", "2"])
        entries = self.open().entries()
        self.assertEqual(
            [r["status"] for r in entries if r["kind"] == "experiment"], ["ok", "running", "ok"]
        )

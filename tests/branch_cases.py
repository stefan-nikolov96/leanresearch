"""Run independent experiments from one persisted decision."""

from contextlib import closing
from contextvars import ContextVar
from functools import partial
from importlib.util import find_spec
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier, Lock
import unittest
from unittest.mock import Mock, patch

from examples import branch_study as demo
from leanresearch.journal import Journal
from leanresearch.reviewed import Study, run_branches


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class BranchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(side_effect=demo.experiment)
        self.confirm = Mock(return_value={"accept": True})
        self.audit = Mock(side_effect=demo.audit)
        self.settings = dict(
            objective=demo.OBJECTIVE,
            tools=dict(experiment=self.trial, measure=demo.measure),
            screen=demo.screen,
            audit=self.audit,
            audit_rate=0,
            search_online=False,
            interactive=True,
        )
        self.root = Study(self.db, "root", **self.settings, confirm=self.confirm)
        packet = self.root.start()["pending"]
        for phase in ("reconnaissance", "discover"):
            reply = demo.policy(phase, packet["view"])
            packet = self.root.submit(packet["id"], reply)["pending"]
        self.assertEqual(packet["phase"], "prioritize")
        self.request = packet
        self.point = self.root.history()[-1]["id"]

    def fork(self, name, model):
        return self.root.fork(self.point, name, policy=partial(demo.policy, model=model))

    def test_overlap_with_limit_and_reuse_finished_siblings_in_input_order(self):
        active = peak = started = 0
        lock = Lock()
        barrier = Barrier(2, timeout=10)

        def experiment(add):
            nonlocal active, peak, started
            with lock:
                started += 1
                active += 1
                peak = max(peak, active)
                first_pair = started <= 2
            try:
                if first_pair:
                    barrier.wait()
                return demo.experiment(add)
            finally:
                with lock:
                    active -= 1

        self.trial.side_effect = experiment
        choices = {"z": "full", "a": "damped", "b": "full"}
        branches = [self.fork(name, model) for name, model in choices.items()]
        results = run_branches(branches, max_concurrency=2)
        self.assertEqual(list(results), list(choices))
        self.assertEqual(peak, 2)
        for name, model in choices.items():
            r = results[name]
            self.assertEqual(r["status"], "unconfirmed", r.get("reason"))
            self.assertEqual(list(r["completed"]), [model])
            self.assertEqual(r["nomination"], model)
            self.assertEqual(r["audit_summary"]["calls"], 1)
            self.assertEqual(r["branch_timing"]["experiment"]["attempts"], 1)
            self.assertNotIn("discover", r["branch_timing"])
        self.assertEqual(results, run_branches(branches))
        self.assertEqual(self.trial.call_count, 3)
        self.confirm.assert_not_called()
        self.assertEqual(self.root.pending(), self.request)
        self.assertEqual(len(Journal(self.db).entries("root")), 3)

    def test_interrupted_child_recovers_its_saved_experiment_independently(self):
        save = Journal.record

        def interrupt(journal, run_id, kind, *args):
            save(journal, run_id, kind, *args)
            if run_id == "first" and kind == "experiment":
                raise RuntimeError("interrupted after write")

        branches = [self.fork("first", "full"), self.fork("second", "damped")]
        with patch.object(Journal, "record", interrupt):
            results = run_branches(branches)
        self.assertEqual(results["first"]["status"], "interrupted")
        self.assertIn("interrupted after write", results["first"]["reason"])
        self.assertEqual(results["second"]["nomination"], "damped")
        repeated = run_branches(
            [
                Study(self.db, name, policy=partial(demo.policy, model=model), **self.settings)
                for name, model in [("first", "full"), ("second", "damped")]
            ]
        )
        self.assertEqual(repeated["first"]["nomination"], "full")
        self.assertEqual(repeated["second"], results["second"])
        self.assertEqual(self.trial.call_count, 2)

    def test_external_request_can_advance_without_a_stale_batch_snapshot(self):
        waiting = self.root.fork(self.point, "waiting")
        other = self.fork("other", "full")
        results = run_branches([waiting, other])
        packet = results["waiting"]["pending"]
        self.assertEqual(results["other"]["status"], "unconfirmed")
        self.assertEqual(run_branches([waiting])["waiting"]["pending"], packet)
        with self.assertRaises(ValueError):
            waiting.submit(self.request["id"], {})
        while packet:
            reply = demo.policy(packet["phase"], packet["view"], model="damped")
            packet = waiting.submit(packet["id"], reply).get("pending")
        repeated = run_branches([waiting, other])
        self.assertEqual(repeated["waiting"]["nomination"], "damped")
        self.assertNotIn("pending", repeated["waiting"])
        self.assertEqual(results["other"], repeated["other"])
        self.assertEqual(self.trial.call_count, 2)

    def test_invalid_batch_cannot_start_work(self):
        branch = self.fork("valid", "full")
        duplicate = Study(self.db, "valid", policy=demo.policy, **self.settings)
        other_point = next(p["id"] for p in self.root.history() if p["next"] == "discover")
        other = self.root.fork(other_point, "different")
        missing = Study(self.db, "missing", **self.settings)
        mismatch = Study(self.db, "valid", **self.settings)
        elsewhere = Study(self.db.with_name("elsewhere.db"), "another", **self.settings)
        for value in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                run_branches([branch], max_concurrency=value)
        for siblings in (
            [],
            [branch, duplicate],
            [branch, self.root],
            [branch, other],
            [branch, missing],
            [branch, elsewhere],
            [mismatch],
        ):
            with self.assertRaises(ValueError):
                run_branches(siblings)
        self.trial.assert_not_called()
        self.assertFalse(self.db.with_name("elsewhere.db").exists())
        self.assertEqual(len(branch.history()), 1)

    def test_batch_resume_preserves_corrections_and_terminal_failures(self):
        self.audit.side_effect = lambda stage, view: {}
        review = self.fork("correct", "full")
        fail = Mock(side_effect=ValueError("invalid policy"))
        failed = self.root.fork(self.point, "failed", policy=fail)
        first = run_branches([review, failed])
        self.assertIn("pending_review", first["correct"])
        self.assertEqual(first["failed"]["status"], "failed")
        self.audit.side_effect = demo.audit
        self.assertEqual(run_branches([review, failed]), first)
        self.audit.assert_called_once()
        fail.assert_called_once()
        self.assertEqual(review.resume()["status"], "unconfirmed")
        self.trial.assert_called_once()

    def test_serial_limit_preserves_the_calling_thread(self):
        private = ContextVar("parent-only", default=None)
        token = private.set("private")
        self.addCleanup(private.reset, token)
        observed = []
        with closing(sqlite3.connect(":memory:")) as connection:

            def local(add):
                connection.execute("SELECT 1")
                observed.append(private.get())
                return demo.experiment(add)

            self.trial.side_effect = local
            results = run_branches(
                [self.fork("one", "full"), self.fork("two", "damped")], max_concurrency=1
            )
        self.assertEqual([r["nomination"] for r in results.values()], ["full", "damped"])
        self.assertEqual(observed, [None, None])
        self.assertEqual(private.get(), "private")

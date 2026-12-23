"""Public agent tools work without a reviewed graph or a prescribed first step."""

from pathlib import Path
from fractions import Fraction
from functools import partial
import json
import tempfile
import unittest
from unittest.mock import Mock, patch

import z3

from leanresearch import research
from leanresearch.discovery import Search, VERSION, CacheMiss
from leanresearch.journal import Journal
from leanresearch.outcomes import summary
from leanresearch.projects import Project
from leanresearch.verification import Check, replay
from leanresearch.workspace import Workspace


class AgentToolsTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.study = self.open(question="Predict peak demand")

    def open(self, **kw):
        return research.open("power", "peak", root=self.root, **kw)

    def test_experiment_can_come_first_and_reopen_without_callback(self):
        def measure(candidate):
            candidate["lag"] += 1
            return {"mae": 1.5}

        first = self.study.experiment({"lag": 2}, run=measure, key="peak-fit")
        self.assertEqual(first["inputs"]["candidate"], {"lag": 2})
        self.assertEqual(first["result"]["mae"], 1.5)
        self.assertEqual(json.loads(json.dumps(first)), first)
        reopened = self.open()
        again = reopened.experiment({"lag": 2}, run=measure, key="peak-fit")
        self.assertEqual(again, first)
        self.assertIn("sha256", first["inputs"]["evaluator"])
        self.assertEqual(reopened.entries(), [first])
        with self.assertRaisesRegex(ValueError, "different"):
            reopened.experiment({"lag": 4}, run=measure, key="peak-fit")
        with self.assertRaisesRegex(ValueError, "different"):
            reopened.experiment({"lag": 2}, run=dict, key="peak-fit")
        self.assertTrue(self.study.results.is_dir())
        Project(self.root / "projects", "power").describe(check=True)
        record = summary(self.root, "power")["investigations"][0]
        self.assertTrue(record["managed"])
        self.assertEqual(record["experiments"], 1)
        self.assertEqual(record["timing"]["attempts"], 1)

    def test_hypothesis_with_verification_and_precise_inputs(self):
        h = self.study.hypothesis("A bounded peak", prediction="Peak stays under 1")
        x = z3.Real("x")
        row = self.study.verify([x <= 1], x < 1, sources=[h["id"]], key="limit")
        self.assertEqual(row["result"]["status"], "refuted")
        self.assertEqual(Fraction(row["result"]["witness"]["x"]), 1)
        self.assertEqual(replay(Check(**row["result"])), "refuted")
        self.assertEqual(row["sources"], [h["id"]])
        with self.assertRaisesRegex(ValueError, "different"):
            self.study.verify([x < 1], x < 1, sources=[h["id"]], key="limit")
        self.assertEqual(self.open().entries(), [h, row])

    def test_discovery_only_sends_query_and_pins_exact_source(self):
        query = "Is the absolute value subadditive?"
        snapshot = Search(query, VERSION, 5, "2025-01-01T00:00:00+00:00", ())
        with patch("leanresearch.discovery.search", return_value=snapshot) as lookup:
            first = self.study.discover(query)
            next_read = self.open().discover(query, online=False, propose=lambda s: [s["query"]])
        lookup.assert_called_once_with(query, cache=self.root / "library", online=True)
        self.assertEqual(first["result"]["hits"], [])
        self.assertEqual(next_read["result"]["search"], first["result"])
        self.assertEqual(next_read["result"]["hypotheses"], [query])
        with self.assertRaises(CacheMiss):
            self.study.discover("Triangle inequality", online=False)
        self.assertEqual(self.open().entries()[-1]["status"], "error")

    def test_failed_calls_and_unknown_sources_cannot_become_evidence(self):
        trial = Mock(side_effect=RuntimeError("failed fit"))
        with self.assertRaisesRegex(RuntimeError, "failed fit"):
            self.study.experiment("rule", run=trial, key="broken")
        (entry,) = self.open().entries()
        self.assertEqual(entry["status"], "error")
        self.assertIn("failed fit", entry["error"])
        for sources in (["broken"], ["missing"], "abc"):
            with self.assertRaises(ValueError):
                self.study.experiment("rule", run=trial, sources=sources)
        with self.assertRaises(ValueError):
            self.study.experiment("rule", run=trial, key="broken")
        trial.assert_called_once()

    def test_nonfinite_data_does_not_leave_an_apparent_success(self):
        trial = Mock(return_value=float("nan"))
        with self.assertRaises(ValueError):
            self.study.experiment({"a": float("inf")}, run=trial)
        trial.assert_not_called()
        with self.assertRaises(ValueError):
            self.study.experiment("bad output", run=trial)
        self.assertEqual([r["status"] for r in self.open().entries()], ["error"])

    def test_isolation_and_compatibility(self):
        first = self.study.hypothesis("Peak shifts", prediction="Later in May")
        other = self.open(question="Predict peak demand", run_id="second")
        self.assertEqual(other.entries(), [])
        with self.assertRaises(ValueError):
            other.experiment({}, sources=[first["id"]], run=dict)
        with self.assertRaises(ValueError):
            self.open(question="Different question")
        with self.assertRaises(ValueError):
            Workspace(self.root).open("power", "peak").resume()
        self.assertEqual(self.open().entries(), [first])

    def test_interrupted_request_does_not_automatically_repeat(self):
        with self.assertRaises(SystemExit):
            self.study.experiment("a", run=Mock(side_effect=SystemExit), key="test")
        retry = Mock()
        with self.assertRaises(ValueError):
            self.open().experiment("a", run=retry, key="test")
        retry.assert_not_called()
        self.assertEqual(self.open().entries()[0]["status"], "running")
        self.assertTrue(Journal(self.study.path / "study.sqlite").entries("main"))

    def test_explicit_run_key_replays_without_executing_again(self):
        measure = Mock(return_value=4)
        one = self.study.experiment({"x": 0}, run=measure, key="stable")
        self.assertEqual(self.open().experiment({"x": 0}, run=measure, key="stable"), one)
        measure.assert_called_once_with({"x": 0})

    def test_replay_distinguishes_classes_descriptors_and_partial_functions(self):
        for key, candidate, original, changed in (
            ("class", "0042", int, str),
            ("method", "Ab", str.lower, str.upper),
            ("partial", [1, 2], partial(sum), partial(min)),
            ("bound", 2, partial(pow, 3), partial(pow, 4)),
        ):
            with self.subTest(key=key):
                self.study.experiment(candidate, run=original, key=key)
                with self.assertRaisesRegex(ValueError, "different"):
                    self.open().experiment(candidate, run=changed, key=key)

    def test_verify_replays_identical_formulas_in_a_fresh_context(self):
        def proof(n):
            ctx = z3.Context()
            keep = [z3.Int(f"z{i}", ctx=ctx) for i in range(n)]
            x, y = z3.Ints("x y", ctx=ctx)
            return self.study.verify([x >= 0, y >= 0], (x + y) * (x + y) >= x * y, key="square")

        self.assertEqual(proof(0), proof(20))

    def test_registered_snapshots_and_graphless_reopen(self):
        import subprocess
        import sys

        src = self.root / "source.txt"
        src.write_text("0.3")
        project = Project(self.root / "projects", "power")
        project.snapshot("load", src, source="fixture", store=self.root / "datasets")
        code = """
import sys
sys.modules['langgraph'] = None
from leanresearch import research
run = research.open('power', 'solar', question='Peak?', datasets=['load'], root=sys.argv[1])
run.experiment('flat', run=str, key='baseline')
"""
        subprocess.run([sys.executable, "-c", code, str(self.root)], check=True)
        study = research.open("power", "solar", root=self.root)
        self.assertEqual(study.entries()[0]["result"], "flat")
        with self.assertRaisesRegex(ValueError, "different inputs"):
            research.open("power", "solar", question="Peak?", root=self.root, run_id="other")

    def test_scoped_review_and_comparison_reopen_without_leaking_a_prior_verdict(self):
        idea = self.study.hypothesis("Drift", prediction="A trend beats persistence")
        first = self.study.experiment(1, run=int, sources=[idea["id"]])
        base = self.study.experiment(0, run=int)
        reviewer = Mock(return_value={"concern": "Check the tail"})
        self.study.question = "Another goal"
        reply = self.study.challenge(first["id"], reviewer=reviewer)
        self.assertEqual(reply["sources"], [first["id"]])
        packet = self.open().review_packet(first["id"])
        self.assertEqual(self.study.review_packet(first["id"]), packet)
        self.assertEqual(packet["question"], "Predict peak demand")
        reviewer.assert_called_once_with(packet)
        self.assertEqual(packet["entries"], [idea, first])
        self.assertNotIn("Check the tail", json.dumps(packet))
        self.assertEqual(self.study.dossier(idea["id"]), [idea, first, reply])
        rows = self.study.compare([base["id"], first["id"]])
        self.assertEqual([r["result"] for r in rows], [0, 1])
        with self.assertRaises(ValueError):
            self.study.challenge("absent", reviewer=reviewer)
        reviewer.assert_called_once()
        with self.assertRaises(ValueError):
            self.study.challenge(first["id"], reviewer=lambda _: {})

    def test_summary_counts_successful_direct_challenges(self):
        item = self.study.experiment("rule", run=str)
        with self.assertRaises(ValueError):
            self.study.challenge(item["id"], reviewer=lambda _: {})
        self.study.challenge(item["id"], reviewer=lambda _: {"risk": "sparse data"})
        report = summary(self.root, "power")["investigations"][0]
        self.assertEqual(report["challenges"], 1)
        self.assertEqual(report["timing"]["attempts"], 3)

    def test_cli_dossier_is_an_ordered_read(self):
        import subprocess
        import sys

        entry = self.study.experiment("rule", run=str, key="forecast")
        self.study.experiment("second", run=str)
        args = [
            sys.executable,
            "-m",
            "leanresearch",
            "--root",
            str(self.root),
            "dossier",
            "power",
            "peak",
            "--target",
            "forecast",
        ]
        self.assertEqual(json.loads(subprocess.check_output(args)), [entry])
        self.assertEqual(len(self.study.dossier()), 2)

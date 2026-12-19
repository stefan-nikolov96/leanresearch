"""Exercise the optional orchestration boundary without any model or network."""
from fractions import Fraction
from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from leanresearch.discovery import CacheMiss
from leanresearch.journal import Journal

# Collect both runners under the optional graph suite.
from tests.diagnostic_cases import DiagnosticTests as DiagnosticTests
from tests.reviewed_cases import ReviewedTests as ReviewedTests

AVAILABLE = (
    find_spec("langgraph") is not None and find_spec("langgraph.checkpoint.sqlite") is not None
)
if AVAILABLE:
    from leanresearch.graph import Action, Finish, run_research


@unittest.skipUnless(AVAILABLE, "install leanresearch[langgraph]")
class GraphTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.calls = []

    def investigate(self, decide, run="trial", **settings):
        def experiment(weight=1):
            self.calls.append(weight)
            return {"mae": Fraction(weight, 3)}

        defaults = dict(
            question="Does correction help?",
            hypotheses=["drift", "noise"],
            budget=2,
            tools={"experiment": experiment},
        )
        return run_research(self.db, run, decide=decide, **{**defaults, **settings})

    def test_adaptive_branching_and_early_stop(self):
        def missing():
            raise CacheMiss("offline")

        def decide(state):
            observations = state["history"]
            if not observations:
                return Action("discovery", "Look for a bound", {})
            if len(observations) == 1:
                self.assertIn("CacheMiss", observations[0]["error"])
                return Action("experiment", "Test drift directly", {"weight": 2}, ["drift"])
            self.assertEqual(state["remaining"], 2)
            self.assertEqual(state["hypotheses"], ["drift"])
            self.assertEqual(observations[1]["result"]["mae"], "2/3")
            return Finish("Nominate drift", 2)

        result = self.investigate(
            decide,
            budget=4,
            tools={"discovery": missing, "experiment": lambda weight: {"mae": Fraction(weight, 3)}},
        )
        self.assertEqual(result["status"], "unconfirmed")
        self.assertEqual(result["nomination"], 2)
        entries = Journal(self.db).entries("trial")
        self.assertEqual(
            [e["kind"] for e in entries], ["research", "discovery", "experiment", "selection"]
        )

    def test_budget_counts_attempts_and_allows_final_decision(self):
        result = self.investigate(lambda _: Action("experiment", "Test", {}))
        self.assertEqual(
            (self.calls, result["status"], result["remaining"]), ([1, 1], "exhausted", 0)
        )
        result = self.investigate(
            lambda state: Action("experiment", "Test", {})
            if state["remaining"]
            else Finish("Weak signal"),
            "other",
            budget=1,
        )
        self.assertEqual((result["status"], len(result["history"])), ("retained", 1))
        self.assertEqual(len(Journal(self.db).entries("trial")), 4)

    def test_failed_attempts_cost_budget(self):
        def invalid():
            raise ValueError("invalid input")

        result = self.investigate(
            lambda _: Action("experiment", "Try", {}), tools={"experiment": invalid}
        )
        self.assertEqual(result["remaining"], 0)
        self.assertEqual([e["error"] for e in result["history"]], ["ValueError: invalid input"] * 2)

    def test_pause_resume_and_sealed_confirmation(self):
        def decide(state):
            if not state["history"]:
                return Action("experiment", "Try correction", {"weight": 2})
            state["history"][0]["inputs"]["weight"] = 99
            return Finish("Freeze", 1)

        def confirm(step):
            self.calls.append(("confirm", step["inputs"]["weight"]))
            return {"accept": False, "reason": "too few observations"}

        paused = self.investigate(decide, confirm=confirm, pause=True)
        self.assertEqual((paused["status"], self.calls), ("paused", [2]))
        self.assertEqual(Journal(self.db).entries("trial")[-1]["kind"], "selection")
        with self.assertRaises(ValueError):
            self.investigate(decide, confirm=confirm)
        with self.assertRaises(ValueError):
            self.investigate(decide, confirm=confirm, resume=True, budget=4)
        for _ in range(2):
            end = self.investigate(
                lambda _: self.fail("no second selection"), confirm=confirm, resume=True
            )
            self.assertEqual(end["status"], "retained")
            self.assertFalse(end["confirmation"]["accept"])
        self.assertEqual(self.calls, [2, ("confirm", 2)])
        self.assertEqual(len(Journal(self.db).entries("trial")), 4)

    def test_crash_after_record_before_checkpoint(self):
        def decide(state):
            return Finish("Freeze", 1) if state["history"] else Action("experiment", "Test", {})

        original = Journal.record

        def crash(journal, run, kind, label, data):
            key = original(journal, run, kind, label, data)
            if kind == "experiment":
                raise RuntimeError("power loss")
            return key

        with patch.object(Journal, "record", crash):
            with self.assertRaisesRegex(RuntimeError, "power loss"):
                self.investigate(decide)
        self.assertEqual(self.calls, [1])
        result = self.investigate(decide, resume=True)
        self.assertEqual((result["nomination"], self.calls), (1, [1]))
        self.assertEqual(len(Journal(self.db).entries("trial")), 3)

    def test_invalid_requests_never_touch_confirmation(self):
        for n, budget in enumerate((True, 0, -1, 1.5)):
            with self.assertRaises(ValueError):
                self.investigate(lambda _: self.fail(), str(n), budget=budget)
        with self.assertRaises(ValueError):
            self.investigate(lambda _: Finish("Missing"), resume=True)
        for i, nominee in enumerate((True, 1, 0, -1, 2)):

            def nominate(s):
                if not s["history"]:
                    return Action("verification", "Check", {})
                return Finish("Invalid", nominee)

            with self.assertRaises(ValueError):
                self.investigate(
                    nominate,
                    f"invalid-{i}",
                    tools={"verification": lambda: "proved"},
                    confirm=lambda _: self.calls.append("sealed"),
                )
        self.assertFalse(self.calls)

    def test_confirmation_error_cannot_promote_or_reenter_search(self):
        def decide(state):
            if state["history"]:
                return Finish("Freeze", 1)
            return Action("experiment", "Try", {})

        def unavailable(_):
            raise OSError("panel unavailable")

        for run, callback in [
            ("unavailable", unavailable),
            ("invalid", lambda _: {"accept": "no"}),
        ]:
            first = self.investigate(decide, run, confirm=callback)
            self.assertEqual(first["status"], "retained")
            self.assertIn("error", first["confirmation"])
            again = self.investigate(decide, run, confirm=lambda _: {"accept": True}, resume=True)
            self.assertEqual(first, again)

    def test_rejected_unregistered_tool_and_failed_nominee(self):
        with self.assertRaisesRegex(ValueError, "Unregistered"):
            self.investigate(lambda _: Action("verification", "Verify", {}))

        def decide(state):
            if state["history"]:
                return Finish("Cannot use invalid result", 1)
            return Action("experiment", "Try", {})

        with self.assertRaisesRegex(ValueError, "successful"):
            self.investigate(decide, "failed", tools={"experiment": lambda: float("nan")})

    def test_resume_after_first_journal_write_failed(self):
        def stop(_):
            return Finish("No change")

        with patch.object(Journal, "record", side_effect=RuntimeError("power loss")):
            with self.assertRaisesRegex(RuntimeError, "power loss"):
                self.investigate(stop)
        result = self.investigate(stop, resume=True)
        self.assertEqual(result["status"], "retained")
        self.assertEqual(
            [e["kind"] for e in Journal(self.db).entries("trial")], ["research", "selection"]
        )

    def test_interruption_preserves_pause_before_confirmation(self):
        def nominate(state):
            if state["history"]:
                return Finish("Choose", 1)
            return Action("experiment", "Try", {})

        def confirm(step):
            self.calls.append("sealed")
            return {"accept": True}

        def interrupt(_):
            raise RuntimeError("interrupted")

        with self.assertRaisesRegex(RuntimeError, "interrupted"):
            self.investigate(interrupt, confirm=confirm, pause=True)
        result = self.investigate(nominate, confirm=confirm, resume=True)
        self.assertEqual(self.calls, [1])
        self.assertEqual(result["status"], "paused")
        self.assertEqual(
            self.investigate(nominate, confirm=confirm, resume=True)["status"], "recommended"
        )
        self.assertEqual(self.calls, [1, "sealed"])

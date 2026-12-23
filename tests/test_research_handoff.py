"""A developer receives reviewed research without a claim of final success."""

from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock

from leanresearch import checkpoints
from leanresearch.journal import Journal
from leanresearch.workspace import Workspace
from tests.plan_cases import propose, screen
from tests.reviewed_cases import IDEA, PROBLEM, measure
from tests.workflow_contracts import altered


DIRECTIONS = [
    dict(id="smooth", next_test="Check smoothing on delayed pairs alone."),
    dict(id="reverse", next_test="Check whether reversals survive a longer delay."),
]
FINISH = dict(next="finish", directions=DIRECTIONS, reason="Smoothing could address delayed pairs.")
REVIEW = dict(
    level=0,
    refs=["objective.success", "measurement.value", "alternatives.reverse.measurement.value"],
    check="Smoothing lost overall but its delay sensitivity remains open. Reversal is a control.",
)


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class ResearchHandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.workspace = Workspace(Path(tmp.name).resolve())
        self.experiment = Mock(
            side_effect=[
                dict(error=2, raw="private trace"),
                dict(error=4, artifact=dict(path="smooth.py", sha256="a" * 64)),
            ]
        )
        self.run = self.open()
        self.db = self.run.path / "study.sqlite"
        self.packet = self.run.start()["pending"]
        self.send(propose("reconnaissance", {}))
        smooth = dict(IDEA, id="smooth", idea="Average stale readings")
        self.send(dict(proposals=[IDEA, smooth, dict(IDEA, id="untested")]))
        self.send(propose("prioritize", self.packet["view"]))
        second = propose("prioritize", self.packet["view"])
        second["formalization"]["claim"] = "Averaging three readings beats repeat"
        second["design"]["inputs"] = {"lag": 3}
        self.send(second)
        self.assertEqual(self.packet["phase"], "prioritize")

    def open(self):
        return self.workspace.open(
            "weather",
            "changes",
            problem=PROBLEM,
            screen=screen,
            audit_rate=0,
            tools=dict(experiment=self.experiment, measure=measure),
        )

    def send(self, response):
        result = self.run.submit(self.packet["id"], response)
        self.packet = result.get("pending")
        return result

    def complete(self):
        self.assertEqual(self.send(FINISH)["status"], "paused")
        self.assertEqual(self.packet["stage"], "handoff")
        self.assertEqual(self.packet["role"], "audit")
        return self.send(REVIEW)

    def test_ranked_loss_survives_without_confirmation_or_reexecution(self):
        result = self.complete()
        self.assertEqual(result["status"], "handoff")
        for field in ("solution", "nomination", "confirmation"):
            self.assertIsNone(result[field])
        packet = result["handoff"]
        self.assertEqual(packet["problem"], PROBLEM)
        loss, win = packet["directions"]
        self.assertEqual([loss["id"], win["id"]], ["smooth", "reverse"])
        self.assertEqual(loss["next_test"], DIRECTIONS[0]["next_test"])
        self.assertTrue(loss["assessment"]["valid"])
        self.assertFalse(loss["assessment"]["eligible"])
        self.assertEqual(loss["measurement"]["value"], 4)
        self.assertEqual(loss["implementation"]["artifact"]["sha256"], "a" * 64)
        self.assertEqual(win["implementation"]["inputs"], {"lag": 2})
        self.assertNotIn("private trace", json.dumps(packet))
        self.assertIsNone(checkpoints.solution(self.db, "main"))
        self.assertEqual(self.open().resume()["handoff"], packet)
        export = subprocess.check_output(
            [sys.executable, "-m", "leanresearch", "handoff", str(self.db), "main"]
        )
        self.assertEqual(json.loads(export), packet)
        self.assertEqual(self.experiment.call_count, 2)

    def test_only_reviewed_directions_with_next_tests_reach_the_auditor(self):
        first = DIRECTIONS[0]
        for invalid in (
            dict(next="finish", nomination="reverse", reason="Lowest error"),
            dict(FINISH, directions=[]),
            dict(FINISH, directions=[first, first]),
            dict(FINISH, directions=[first, dict(first, id="untested")]),
            dict(FINISH, directions=[dict(id="smooth")]),
        ):
            with self.subTest(invalid=invalid):
                before = self.packet["view"]
                self.assertEqual(self.send(invalid)["status"], "paused")
                self.assertIn("error", self.packet)
                self.assertEqual(self.packet["view"], before)
        self.assertEqual(self.complete()["status"], "handoff")

    def test_incomplete_review_retries_and_challenge_returns_to_prioritization(self):
        self.send(FINISH)
        self.assertIsNone(checkpoints.handoff(self.db, "main"))
        self.send(dict(REVIEW, refs=REVIEW["refs"][:-1]))
        self.assertIn("error", self.packet)
        concern = "A pooled score cannot settle the delayed-pair claim."
        self.send(dict(level=4, concern=concern, refs=["measurement.value"]))
        self.assertEqual(self.packet["phase"], "prioritize")
        self.assertEqual(self.packet["view"]["handoff_feedback"]["concern"], concern)
        result = self.send(dict(next="finish", reason="Insufficient delay evidence"))
        self.assertEqual(result["status"], "retained")
        self.assertIsNone(result.get("handoff"))
        self.assertEqual(self.experiment.call_count, 2)

    def test_a_blocked_trial_cannot_be_submitted_again_for_a_fresh_audit(self):
        self.send(FINISH)
        self.send(
            dict(level=5, blocked="smooth", refs=["measurement.value"], concern="Wrong split")
        )
        self.assertIn("smooth", self.packet["view"]["rejected"])
        self.send(FINISH)
        self.assertIn("error", self.packet)
        self.send(dict(FINISH, directions=DIRECTIONS[1:]))
        self.assertEqual(self.packet["view"]["handoff_feedback"]["concern"], "Wrong split")

    def test_export_rechecks_nonleading_experiment_and_audit(self):
        self.complete()
        rows = Journal(self.db).entries("main")
        trial = next(row for row in rows if row["kind"] == "experiment")
        choice, review = rows[-3:-1]
        for row, path in [
            (trial, "$.result.raw"),
            (choice, "$.result.directions[1].next_test"),
            (review, "$.result.check"),
        ]:
            with self.subTest(path=path), altered(self.db, row, path, "replaced"):
                with self.assertRaises(ValueError):
                    checkpoints.handoff(self.db, "main")

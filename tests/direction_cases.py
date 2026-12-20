"""Reopen a research direction without losing the approved experiment."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call

from leanresearch.reviewed import run_reviewed
from tests.reviewed_cases import IDEA, OBJECTIVE, approve, audit, measure, policy


CHALLENGE = dict(
    kind="direction",
    alternative="Average the pair of updates to suppress noise.",
    prediction="Averaging lowers MAE if paired updates are noisy.",
    test="Compare both forecasts on matched delayed readings.",
    why_now="The reversal still leaves two units of error on paired readings.",
)
OBJECTION = dict(
    level=4,
    concern="Reversal treats noise in the last update as a trend.",
    refs=["facts.trace", "measurement.value"],
    challenge=CHALLENGE,
)


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class DirectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(side_effect=[{"error": 2}, {"error": 1}])
        self.confirm = Mock(return_value={"accept": True})

    def study(self, decide, review, *, challenge_evidence=False):
        def screen(stage, view):
            if challenge_evidence and stage == "evidence":
                return OBJECTION
            reply = approve(stage, view)
            if stage == "hypothesis":
                fact = view["proposal"]["observation"]
                reply["refs"] = [f"facts.{fact}", "formalization.claim"]
            return reply

        return run_reviewed(
            self.db,
            "direction",
            objective=OBJECTIVE,
            policy=decide,
            screen=screen,
            audit=review,
            audit_rate=0,
            tools={"experiment": self.trial, "measure": measure},
            confirm=self.confirm,
        )

    def test_selection_reopens_comparison_and_only_discovery_promotes_the_rival(self):
        def decide(phase, view):
            if phase == "argue":
                self.assertEqual(view["comments"][-1]["challenge"], CHALLENGE)
                return dict(
                    route="reconsider",
                    objection=view["concern"],
                    impact="The paired mean could replace the reversal.",
                    test=CHALLENGE["test"],
                    reason="Reversal beats repeat but paired noise remains unexplained.",
                    refs=["objective.success", "measurement.value"],
                )
            if phase == "prioritize" and view["opportunities"]:
                self.assertEqual(view["queue"], [])
                self.assertTrue(view["dossiers"]["reverse"]["assessment"]["eligible"])
                self.assertEqual(view["completed"]["reverse"]["value"], 2)
                ((key, item),) = view["opportunities"].items()
                self.assertEqual(item["observation"], "result_reverse")
                self.assertEqual(item["contrast"], OBJECTION["concern"])
                self.assertEqual(item["test"], CHALLENGE["test"])
                return dict(
                    next="discover",
                    reason="Test a competing explanation.",
                    comparison=dict(opportunity=key, reason="Another lag cannot isolate noise."),
                )
            if phase == "discover" and view.get("opportunities"):
                rival = dict(
                    IDEA,
                    id="mean",
                    observation="result_reverse",
                    opportunity=next(iter(view["opportunities"])),
                    idea=CHALLENGE["alternative"],
                    prediction=CHALLENGE["prediction"],
                )
                return {"proposals": [rival]}
            if phase == "formalize" and view["proposal"]["id"] == "mean":
                return dict(policy(phase, view), claim=CHALLENGE["prediction"])
            if phase == "design" and view["proposal"]["id"] == "mean":
                return dict(policy(phase, view), inputs={"average": True})
            if phase == "prioritize" and "mean" in view["completed"]:
                return dict(next="finish", nomination="mean", reason="Lowest matched MAE.")
            return policy(phase, view)

        def review(stage, view):
            if stage == "selection" and view["proposal"]["id"] == "reverse":
                return OBJECTION
            return audit(stage, view)

        reviewer = Mock(side_effect=review)
        result = self.study(decide, reviewer)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(result["facts"]["result_reverse"]["value"], 2)
        self.assertEqual(result["nomination"], "mean")
        self.assertEqual(self.trial.call_args_list, [call(lag=2), call(average=True)])
        self.assertEqual([c.args[0] for c in reviewer.call_args_list], ["selection", "selection"])
        self.confirm.assert_called_once()
        self.assertEqual(self.confirm.call_args.args[0]["proposal"], "mean")

    def test_evidence_challenge_is_audited_before_preserving_the_rival_for_later(self):
        reviewer = Mock(side_effect=audit)

        def decide(phase, view):
            if phase == "argue":
                return dict(
                    policy(phase, view),
                    route="reconsider",
                    reason="Pooled error cannot rule out noise in the last reading.",
                    test=CHALLENGE["test"],
                    refs=["objective.metric", "measurement.value"],
                )
            if phase == "prioritize" and view["completed"]:
                self.assertEqual(reviewer.call_args.args[0], "evidence")
                ((key, item),) = view["opportunities"].items()
                self.assertEqual(item["observation"], "result_reverse")
                self.assertTrue(view["dossiers"]["reverse"]["assessment"]["eligible"])
                return dict(
                    next="finish",
                    nomination="reverse",
                    reason="Reverse reduced matched MAE.",
                    comparison=dict(opportunity=key, reason="Noise needs fresh paired readings."),
                )
            return policy(phase, view)

        result = self.study(decide, reviewer, challenge_evidence=True)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual([c.args[0] for c in reviewer.call_args_list], ["evidence", "selection"])
        self.trial.assert_called_once_with(lag=2)
        self.confirm.assert_called_once()
        self.assertEqual(self.confirm.call_args.args[0]["proposal"], "reverse")

    def test_direction_objection_must_justify_spending_on_an_alternative(self):
        decide = Mock(side_effect=policy)
        incomplete = dict(OBJECTION, challenge=dict(CHALLENGE, why_now=" "))
        result = self.study(decide, lambda stage, view: incomplete)
        self.assertEqual(result["status"], "failed")
        self.assertIn("why_now", result["reason"])
        self.assertNotIn("argue", [c.args[0] for c in decide.call_args_list])
        self.confirm.assert_not_called()

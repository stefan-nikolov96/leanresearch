"""Reopen a research direction without losing the approved experiment."""

from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, call

from leanresearch.journal import Journal
from leanresearch.reviewed import Study, run_reviewed
from tests.reviewed_cases import IDEA, OBJECTIVE, approve, audit, measure, policy, qualify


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


def rediscover(view):
    """A fresh discovery context only knows the selected comparison through its input."""
    target = view["feedback"]
    key = target["opportunity"]
    rival = dict(
        id="mean",
        observation=view["opportunities"][key]["observation"],
        opportunity=key,
        idea=target["alternative"],
        prediction=target["prediction"],
        falsifier="The rival does not reduce matched error.",
    )
    return {"proposals": [rival]}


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
        accepted_test = "Compare both forecasts on held-back development pairs."

        def decide(phase, view):
            if phase == "argue":
                return dict(
                    route="reconsider",
                    objection=view["concern"],
                    impact="The paired mean could replace the reversal.",
                    test=accepted_test,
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
                self.assertEqual(item["test"], accepted_test)
                return dict(
                    next="discover",
                    reason="Test a competing explanation.",
                    comparison=dict(opportunity=key, reason="Another lag cannot isolate noise."),
                )
            if phase == "discover" and view.get("opportunities"):
                return rediscover(view)
            if phase == "formalize" and view["proposal"]["id"] == "mean":
                return dict(policy(phase, view), claim=view["proposal"]["prediction"])
            if phase == "design" and view["proposal"]["id"] == "mean":
                return dict(policy(phase, view), inputs={"average": True})
            if phase == "prioritize" and "mean" in view["completed"]:
                return dict(next="finish", nomination="mean", reason="Lowest matched MAE.")
            return policy(phase, view)

        def review(stage, view):
            name = view["proposal"]["id"]
            if stage == "selection":
                self.assertNotIn("result_" + name, view["facts"])
            if stage == "selection" and name == "reverse":
                return dict(OBJECTION, challenge=dict(CHALLENGE, private_note="Withhold this"))
            reply = audit(stage, view)
            if stage == "selection":
                self.assertEqual(view["facts"]["result_reverse"]["value"], 2)
                reply["refs"].append("facts.result_reverse.value")
            return reply

        reviewer = Mock(side_effect=review)
        planner = Mock(side_effect=decide)
        result = self.study(planner, reviewer)
        self.assertEqual(result["status"], "recommended", result["reason"])
        initial, follow_up = [v for (phase, v), _ in planner.call_args_list if phase == "discover"]
        self.assertNotIn("feedback", initial)
        objection = result["dossiers"]["reverse"]["comments"][-1]
        self.assertEqual(
            follow_up["feedback"],
            dict(
                CHALLENGE,
                opportunity=next(iter(result["opportunities"])),
                objection_id=objection["id"],
                test=accepted_test,
            ),
        )
        self.assertEqual(result["facts"]["result_reverse"]["value"], 2)
        self.assertEqual(result["nomination"], "mean")
        self.assertEqual(self.trial.call_args_list, [call(lag=2), call(average=True)])
        self.assertEqual([c.args[0] for c in reviewer.call_args_list], ["selection", "selection"])
        self.confirm.assert_called_once()
        self.assertEqual(self.confirm.call_args.args[0]["proposal"], "mean")

    def test_qualified_renomination_preserves_an_objection_without_a_claim(self):
        def decide(phase, view):
            if phase == "argue":
                return dict(
                    route="reconsider",
                    impact="A different mechanism could perform better.",
                    reason="Paired noise might explain the gain.",
                    refs=["objective.success", "measurement.value"],
                )
            reply = policy(phase, view)
            if phase == "prioritize" and view["opportunities"]:
                reply["comparison"] = dict(
                    opportunity=next(iter(view["opportunities"])),
                    reason="Testing the alternative requires fresh paired observations.",
                )
            return reply

        def review(stage, view):
            if stage == "selection" and not view["comments"]:
                return OBJECTION
            reply = audit(stage, view)
            if stage == "selection":
                reply["responses"] = [qualify(view["comments"][0])]
            return reply

        study = Study(
            self.db,
            "direction",
            objective=OBJECTIVE,
            policy=decide,
            screen=approve,
            audit=review,
            audit_rate=0,
            tools=dict(experiment=self.trial, measure=measure),
            confirm=self.confirm,
        )
        result = study.start()
        self.assertEqual(result["status"], "recommended", result["reason"])
        handoff = result["solution"]
        (objection,) = result["dossiers"]["reverse"]["comments"]
        self.assertEqual(
            handoff["limitations"]["qualifications"],
            [
                dict(
                    step=objection["id"],
                    concern=OBJECTION["concern"],
                    reason=qualify(objection)["reason"],
                )
            ],
        )
        journal = Journal(self.db)
        before = journal.entries("direction")
        self.assertEqual(study.resume()["solution"], handoff)
        exported = subprocess.check_output(
            [sys.executable, "-m", "leanresearch", "solution", str(self.db), "direction"]
        )
        self.assertEqual(json.loads(exported), handoff)
        self.assertEqual(journal.entries("direction"), before)
        self.trial.assert_called_once()
        self.confirm.assert_called_once()

    def test_comparing_an_ordinary_opportunity_keeps_other_rivals_blind(self):
        def review(stage, view):
            ordinary = dict(
                id="review_other",
                observation="trace",
                contrast="A timing gap remains.",
                test="Inspect raw timestamps.",
                source="reverse",
                objection_id=123,
            )
            return dict(OBJECTION, opportunities=[ordinary])

        def decide(phase, view):
            if phase == "argue":
                return dict(
                    policy(phase, view),
                    route="reconsider",
                    reason="Compare both leads.",
                    refs=["objective.success", "measurement.value"],
                )
            if phase == "prioritize" and view["opportunities"]:
                pending = view["opportunities"]
                key = "review_other" if "review_other" in pending else next(iter(pending))
                return dict(
                    next="discover" if key == "review_other" else "finish",
                    reason="Check timing first and await fresh timestamps.",
                    comparison=dict(opportunity=key, reason="Pairs require timestamps."),
                )
            if phase == "discover" and view.get("opportunities"):
                self.assertNotIn("feedback", view)
                self.assertEqual(len(view["opportunities"]), 2)
                for item in view["opportunities"].values():
                    self.assertEqual(set(item), {"observation", "contrast"})
                return {"proposals": [dict(IDEA, id="timing", opportunity="review_other")]}
            return policy(phase, view)

        result = self.study(decide, review)
        self.assertEqual(result["status"], "retained", result["reason"])
        self.assertEqual(result["opportunities"]["review_other"]["status"], "promoted")
        self.trial.assert_called_once()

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

    def test_failed_evidence_audit_withdraws_accepted_comparison(self):
        def decide(phase, view):
            reply = policy(phase, view)
            if phase == "argue" and view["comments"][-1]["level"] == 4:
                reply.update(
                    route="reconsider",
                    reason="Compare the paired readings.",
                    refs=["objective.metric", "measurement.value"],
                )
            return reply

        def block(stage, view):
            return dict(level=5, refs=["measurement.value"], concern="Invalid denominator.")

        result = self.study(decide, block, challenge_evidence=True)
        self.assertEqual(result["status"], "retained", result["reason"])
        (item,) = result["opportunities"].values()
        self.assertEqual(item["status"], "withdrawn")
        self.confirm.assert_not_called()

    def test_direction_objection_must_justify_spending_on_an_alternative(self):
        decide = Mock(side_effect=policy)
        incomplete = dict(OBJECTION, challenge=dict(CHALLENGE, why_now=" "))
        result = self.study(decide, lambda stage, view: incomplete)
        self.assertEqual(result["status"], "failed")
        self.assertIn("why_now", result["reason"])
        self.assertNotIn("argue", [c.args[0] for c in decide.call_args_list])
        self.confirm.assert_not_called()

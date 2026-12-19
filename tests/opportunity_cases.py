"""Research directions remain visible without granting reviewers a queue."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.journal import Journal
from leanresearch.reviewed import run_reviewed
from tests.reviewed_cases import IDEA, OBJECTIVE, approve, audit, comparison, measure, policy


CONTRAST = dict(
    id="gap",
    observation="trace",
    contrast="The two groups move in opposite directions after a delay.",
    test="Check the sign by group on other days.",
)
COMPARE = dict(opportunity="gap", reason="Test the pooled reversal first as a control.")


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class OpportunityTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(return_value={"error": 2})

    def run_study(self, decide, name="run", screen=approve, audit=audit, audit_rate=0, **options):
        return run_reviewed(
            self.db,
            name,
            objective=OBJECTIVE,
            policy=decide,
            screen=screen,
            audit=audit,
            audit_rate=audit_rate,
            tools={"experiment": self.trial, "measure": measure},
            **options,
        )

    def test_compare_then_promote_in_discovery_after_interruption(self):
        def decide(phase, view):
            if phase == "reconnaissance":
                return dict(policy(phase, view), opportunities=[CONTRAST])
            if phase == "discover":
                self.assertNotIn("interpretations", view)
                self.assertEqual(view["opportunities"]["gap"]["contrast"], CONTRAST["contrast"])
                if "result_reverse" in view["facts"]:
                    return {"proposals": [dict(IDEA, id="groups", opportunity="gap")]}
            if phase == "prioritize" and view.get("opportunities"):
                if view["completed"]:
                    self.assertFalse(view["queue"])
                    return dict(
                        next="discover",
                        reason="Pooled gain",
                        comparison=dict(
                            opportunity="gap", reason="Test whether it extends to each group."
                        ),
                    )
                self.assertEqual(len(view["queue"]), 1)
                return dict(policy(phase, view), comparison=COMPARE)
            return policy(phase, view)

        save = Journal.record

        def interrupt(journal, run, kind, *args):
            save(journal, run, kind, *args)
            if kind == "prioritize":
                raise RuntimeError("interrupted")

        with patch.object(Journal, "record", interrupt), self.assertRaisesRegex(
            RuntimeError, "interrupted"
        ):
            self.run_study(decide)
        result = self.run_study(decide, resume=True)
        self.assertEqual(result["status"], "unconfirmed", result["reason"])
        self.assertEqual(set(result["completed"]), {"reverse", "groups"})
        record = result["opportunities"]["gap"]
        self.assertEqual((record["status"], record["proposal"]), ("promoted", "groups"))
        self.assertEqual(record["step"], 1)
        self.assertEqual(self.trial.call_count, 2)
        decisions = [
            e["data"]["result"]
            for e in Journal(self.db).entries("run")
            if e["kind"] == "prioritize"
        ]
        self.assertEqual(decisions[0]["comparison"], COMPARE)
        self.assertNotIn("comparison", decisions[2])

    def test_review_can_flag_a_negative_result_but_cannot_enqueue_it(self):
        def review(stage, view):
            answer = approve(stage, view)
            if stage == "evidence":
                answer.update(opportunities=[dict(CONTRAST, observation="result_reverse")])
            return answer

        def decide(phase, view):
            if phase == "prioritize" and view["completed"]:
                self.assertEqual(view["queue"], [])
                self.assertEqual(view["opportunities"]["gap"]["observation"], "result_reverse")
                return dict(
                    next="finish",
                    reason="Retain baseline",
                    comparison=dict(
                        opportunity="gap", reason="Need disjoint data to test the reversal."
                    ),
                )
            return policy(phase, view)

        self.trial.return_value = {"error": 4}
        result = self.run_study(decide, screen=review, audit=approve, audit_rate=1)
        self.assertEqual(result["status"], "retained", result["reason"])
        self.assertEqual(list(result["dossiers"]), ["reverse"])
        self.assertEqual(result["opportunities"]["gap"]["status"], "open")
        self.trial.assert_called_once()

    def test_invalid_sources_promotions_and_missing_comparisons_fail_before_compute(self):
        for i, (records, link, decision) in enumerate(
            [
                ([dict(CONTRAST, observation="unknown")], {}, {}),
                ([CONTRAST, CONTRAST], {}, {}),
                ([dict(CONTRAST, test=" ")], {}, {}),
                ([], {"opportunity": "missing"}, {}),
                ([CONTRAST], {"opportunity": "gap", "observation": "other"}, {}),
                ([CONTRAST], {}, {}),
                ([CONTRAST], {}, {"comparison": dict(COMPARE, opportunity="missing")}),
            ]
        ):

            def decide(phase, view):
                if phase == "reconnaissance":
                    return dict(
                        facts={"trace": 1, "other": 2}, interpretations=[], opportunities=records
                    )
                if phase == "discover":
                    return {"proposals": [dict(IDEA, **link)]}
                return dict(policy(phase, view), **decision)

            with self.subTest(case=i):
                self.assertEqual(self.run_study(decide, str(i))["status"], "failed")
        self.trial.assert_not_called()

    def test_repair_withdraws_stale_opportunity_even_if_fact_id_is_reused(self):
        def screen(stage, view):
            if stage == "evidence" and "feedback" not in view:
                return dict(
                    comparison(stage, view),
                    level=2,
                    claim="Stable",
                    concern="Timing",
                    opportunities=[dict(CONTRAST, observation="result_reverse")],
                )
            return approve(stage, view)

        def block(stage, view):
            if stage == "selection":
                return dict(level=5, refs=["measurement.value"], concern="Wrong denominator")
            return approve(stage, view)

        def decide(phase, view):
            if phase == "argue":
                return dict(policy(phase, view), route="measure")
            if phase == "prioritize" and view["completed"]:
                if view.get("opportunities"):
                    return dict(policy(phase, view), comparison=COMPARE)
                return dict(next="finish", reason="Revised score lacks support")
            return policy(phase, view)

        result = self.run_study(decide, screen=screen, audit=block)
        self.assertEqual(result["status"], "retained")
        self.assertIn("result_reverse", result["facts"])
        self.assertEqual(result["opportunities"]["gap"]["status"], "withdrawn")
        self.trial.assert_called_once()

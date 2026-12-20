"""One empirical preflight must preserve both scientific and execution checks."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.journal import Journal
from leanresearch.reviewed import run_reviewed
from tests.diagnostic_cases import policy, request_losses, resolve
from tests.reviewed_cases import OBJECTIVE, measure


def propose(phase, view):
    reply = policy(phase, view)
    if phase == "prioritize" and view["queue"]:
        reply.update(formalization=policy("formalize", view), design=policy("design", view))
    return reply


def screen(stage, view):
    if stage != "plan":
        return resolve(stage, view)
    return dict(
        level=0,
        refs=["facts.trace", "formalization.claim", "design.inputs"],
        check="The proposed lag uses only earlier paired readings to test reversal.",
    )


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class PlanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(return_value={"error": 2})
        self.confirm = Mock(return_value={"accept": True})
        self.tools = dict(experiment=self.trial, measure=measure)

    def study(self, name="run", **options):
        defaults = dict(
            objective=OBJECTIVE,
            policy=propose,
            screen=screen,
            audit=resolve,
            audit_rate=0,
            tools=self.tools,
            confirm=self.confirm,
            search_online=False,
        )
        return run_reviewed(self.db, name, **{**defaults, **options})

    def test_require_both_judgments_before_spending(self):
        for missing in ("facts.trace", "formalization.claim", "design.inputs"):
            with self.subTest(missing=missing):

                def incomplete(stage, view):
                    reply = screen(stage, view)
                    if stage == "plan":
                        reply["refs"].remove(missing)
                    return reply

                result = self.study(missing, screen=incomplete)
                self.assertEqual(result["status"], "failed")
                self.assertIn(missing, result["reason"])
        self.trial.assert_not_called()
        self.confirm.assert_not_called()

    def test_inline_design_cannot_bypass_a_required_proof(self):
        def proof(phase, view):
            reply = propose(phase, view)
            if "formalization" in reply:
                reply["formalization"].pop("empirical")
                reply["formalization"].update(verification={})
            return reply

        self.tools["verification"] = Mock(return_value={"status": "proved"})
        result = self.study(policy=proof)
        self.assertEqual(result["status"], "failed", result["reason"])
        self.tools["verification"].assert_not_called()
        self.trial.assert_not_called()
        self.confirm.assert_not_called()

    def test_one_blind_audit_combines_all_material_changes_and_rechecks_repairs(self):
        for route in ("design", "formalize"):
            with self.subTest(route=route):
                self.trial.reset_mock()

                def revise(phase, view):
                    reply = propose(phase, view)
                    if "formalization" in reply:
                        reply["formalization"].update(
                            family="reverse", review_triggers=["methodology"]
                        )
                        reply["design"].update(
                            control="mean", review_triggers=["isolation"], inputs={"lag": -1}
                        )
                    if phase == "argue":
                        reply["route"] = route
                    return reply

                def inspect(stage, view):
                    if stage in ("plan", "hypothesis", "experiment"):
                        self.trial.assert_not_called()
                        self.assertNotIn("leads", view)
                    if stage == "plan" and view["design"]["inputs"]["lag"] < 0:
                        return dict(level=5, refs=["design.inputs.lag"], concern="Future input")
                    return screen(stage, view)

                audit = Mock(side_effect=inspect)
                result = self.study(route, policy=revise, audit=audit)
                self.assertEqual(result["status"], "recommended", result["reason"])
                rechecks = ["plan"] if route == "design" else ["hypothesis", "experiment"]
                self.assertEqual(
                    [c.args[0] for c in audit.call_args_list], ["plan", *rechecks, "selection"]
                )
                triggers = result["audit_summary"]["by_trigger"]
                self.assertTrue(
                    {"new_family", "methodology", "control", "isolation", "recheck"}
                    <= triggers.keys()
                )
                self.trial.assert_called_once_with(lag=2)

    def test_plan_diagnostic_uses_saved_measurement_before_evidence_review(self):
        def review(stage, view):
            reply = screen(stage, view)
            if stage == "plan":
                reply = dict(
                    request_losses("experiment", view), refs=reply["refs"], check=reply["check"]
                )
            if stage == "evidence":
                self.assertEqual(list(view["diagnostics"].values()), [{"losses": 2}])
            return reply

        diagnostic = self.tools["diagnostic"] = Mock(return_value={"losses": 2})
        result = self.study(screen=review)
        self.assertEqual(result["status"], "recommended", result["reason"])
        diagnostic.assert_called_once()
        self.assertEqual(diagnostic.call_args.args[0]["measurement"]["value"], 2)
        self.trial.assert_called_once_with(lag=2)

    def test_resume_reuses_the_committed_plan_and_sampled_review(self):
        original = Journal.record

        def interrupt(journal, run, kind, label, data):
            original(journal, run, kind, label, data)
            if kind == "audit" and data["stage"] == "plan":
                raise RuntimeError("interruption")

        decide = Mock(side_effect=propose)
        reviewer = Mock(side_effect=screen)
        options = dict(audit_rate=1, audit=reviewer, policy=decide)
        with patch.object(Journal, "record", interrupt), self.assertRaisesRegex(
            RuntimeError, "interruption"
        ):
            self.study(**options)
        self.trial.assert_not_called()
        result = self.study(resume=True, **options)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(
            [c.args[0] for c in decide.call_args_list],
            ["reconnaissance", "discover", "prioritize", "prioritize"],
        )
        self.assertEqual(
            [c.args[0] for c in reviewer.call_args_list], ["plan", "evidence", "selection"]
        )
        self.trial.assert_called_once_with(lag=2)
        self.confirm.assert_called_once()

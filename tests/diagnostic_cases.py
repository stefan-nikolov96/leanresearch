"""Integration checks for dossier evidence and recovery."""

from importlib.util import find_spec
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.checkpoints import solution
from leanresearch.journal import Journal
from leanresearch.reviewed import run_reviewed
from tests.reviewed_cases import (
    IDEA,
    OBJECTIVE,
    REFS,
    approve,
    comparison,
    measure,
    policy as base_policy,
    qualify,
)


def policy(phase, view):
    answer = base_policy(phase, view)
    if phase == "prioritize" and view.get("pending_diagnostics"):
        answer["diagnostic_impacts"] = {
            key: f"{finding['result']['losses']} delayed losses limit the claim to pooled MAE."
            for key, finding in view["pending_diagnostics"].items()
        }
    return answer


def request_losses(stage, view):
    return dict(
        comparison(stage, view),
        level=3,
        claim="Improves every reading",
        concern="A pooled gain can conceal reversals",
        diagnostic=dict(
            measurement="Count losses on delayed readings",
            if_supported="Zero losses support the claim on this sample",
            if_refuted="Any loss limits the claim to pooled performance",
            inputs={"group": "delayed"},
        ),
    )


def resolve(stage, view):
    response = approve(stage, view)
    if stage == "selection":
        response["responses"] = [
            qualify(c) for c in view["comments"] if c["status"] == "unresolved"
        ]
    return response


def review(stage, view):
    if stage == "experiment":
        return request_losses(stage, view)
    return resolve(stage, view)


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class DiagnosticTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(return_value={"error": 2})
        self.confirm = Mock(return_value={"accept": True})
        self.diagnostic = Mock(return_value={"losses": 2, "meets_rule": False})
        self.tools = dict(experiment=self.trial, measure=measure, diagnostic=self.diagnostic)

    def study(self, name="run", **options):
        defaults = dict(
            objective=OBJECTIVE,
            policy=policy,
            screen=review,
            audit=resolve,
            audit_rate=0,
            tools=self.tools,
            confirm=self.confirm,
        )
        return run_reviewed(self.db, name, **{**defaults, **options})

    def test_interrupted_secondary_check_reuses_committed_observation_and_freezes_once(self):
        record = Journal.record

        def crash(journal, run, kind, label, data):
            key = record(journal, run, kind, label, data)
            if kind == "diagnostic":
                raise RuntimeError("interruption")
            return key

        screen = Mock(side_effect=review)
        auditor = Mock(side_effect=resolve)
        with patch.object(Journal, "record", crash), self.assertRaisesRegex(
            RuntimeError, "interruption"
        ):
            self.study(pause=True, screen=screen, audit=auditor)
        paused = self.study(resume=True, screen=screen, audit=auditor)
        self.assertEqual(paused["status"], "paused")
        self.confirm.assert_not_called()
        result = self.study(resume=True, screen=screen, audit=auditor)
        self.assertEqual(result["status"], "recommended")
        self.assertEqual(result["dossiers"], paused["dossiers"])
        dossier = result["dossiers"]["reverse"]
        (comment,) = dossier["comments"]
        self.assertEqual(comment["status"], "qualified")
        self.assertIn("2 delayed losses", comment["impact"])
        request = self.diagnostic.call_args.args[0]["comment"]["diagnostic"]
        self.assertEqual(request["inputs"], {"group": "delayed"})
        self.assertEqual(dossier["measurement"]["value"], 2)
        self.assertTrue(dossier["measurement"]["meets_rule"])
        self.assertEqual(dossier["diagnostics"][str(comment["id"])]["losses"], 2)
        self.trial.assert_called_once()
        self.diagnostic.assert_called_once()
        self.assertEqual(self.diagnostic.call_args.args[0]["measurement"]["value"], 2)
        self.confirm.assert_called_once()
        self.assertNotIn("diagnostics", self.confirm.call_args.args[0])
        self.assertEqual(
            [s for (s, v), _ in screen.call_args_list],
            ["hypothesis", "experiment", "evidence"],
        )
        self.assertEqual([s for (s, v), _ in auditor.call_args_list], ["selection"])
        self.assertEqual(screen.call_args_list[2].args[1]["diagnostics"], dossier["diagnostics"])

    def remeasure(self, **options):
        def audit(stage, view):
            if stage == "selection" and "feedback" not in view:
                return dict(level=4, concern="Possible scoring error", refs=["measurement.value"])
            return resolve(stage, view)

        def revise(phase, view):
            answer = policy(phase, view)
            if phase == "argue":
                answer["route"] = "measure"
            return answer

        return self.study(policy=revise, audit=audit, **options)

    def test_confirmation_and_export_require_the_remeasured_diagnostic(self):
        self.diagnostic.side_effect = [{"losses": 2}, {"losses": 0, "opportunities": []}]
        self.assertEqual(self.remeasure(pause=True)["status"], "paused")
        old, current = [e for e in Journal(self.db).entries("run") if e["kind"] == "diagnostic"]
        self.assertEqual(old["data"]["comment_id"], current["data"]["comment_id"])

        def replace(**changes):
            data = json.dumps({**current["data"], **changes})
            with sqlite3.connect(self.db) as db:
                db.execute("UPDATE evidence SET data=? WHERE id=?", (data, current["id"]))

        replace(result=old["data"]["result"])
        with self.assertRaisesRegex(ValueError, "diagnostic"):
            self.remeasure(resume=True)
        self.confirm.assert_not_called()
        replace()
        self.assertEqual(self.remeasure(resume=True)["status"], "recommended")
        self.assertTrue(solution(self.db, "run"))
        for change in (
            dict(result=old["data"]["result"]),
            dict(result={"losses": False}),
            dict(comment_id=999),
            dict(proposal="another"),
            dict(stage="selection"),
            dict(error="failed"),
        ):
            replace(**change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "diagnostic"):
                solution(self.db, "run")
        self.confirm.assert_called_once()

    def test_failed_or_unavailable_diagnostic_requires_a_qualification(self):
        self.diagnostic.side_effect = ValueError("Missing groups")
        for key in ("failure", "absent"):
            if key == "absent":
                del self.tools["diagnostic"]
            result = self.study(key)
            self.assertEqual(result["status"], "recommended")
            dossier = result["dossiers"]["reverse"]
            self.assertFalse(dossier["diagnostics"])
            self.assertEqual(dossier["comments"][0]["status"], "qualified")
        self.diagnostic.assert_called_once()

    def test_selection_repair_reuses_only_valid_work(self):
        def score(view):
            if "feedback" in view:
                self.assertNotIn("result_reverse", view["facts"])
                return dict(measure(view), value=4, meets_rule=False)
            return measure(view)

        self.tools["measure"] = score
        result = self.remeasure()
        self.assertEqual(result["status"], "retained")
        self.assertEqual(result["facts"]["result_reverse"]["value"], 4)
        self.assertIsNone(result["nomination"])
        self.trial.assert_called_once()
        self.confirm.assert_not_called()

    def test_evidence_diagnostic_is_separate_and_receives_only_one_call(self):
        def screen(stage, view):
            if stage == "evidence":
                return request_losses(stage, view)
            return approve(stage, view)

        result = self.study(screen=screen)
        self.assertEqual(result["status"], "recommended")
        self.assertEqual(self.diagnostic.call_args.args[0]["comment"]["stage"], "evidence")
        self.diagnostic.assert_called_once()
        self.trial.assert_called_once()

    def test_diagnostic_requires_distinguishable_outcomes_and_a_decision(self):
        def generic(stage, view):
            response = review(stage, view)
            if stage == "experiment":
                response["diagnostic"] = request
            return response

        for i, request in enumerate(
            [
                "Check robustness",
                dict(measurement="Count losses", if_supported="continue"),
                dict(measurement="Count losses", if_supported="continue", if_refuted="continue"),
            ]
        ):
            self.assertEqual(self.study(str(i), screen=generic)["status"], "failed")
        self.trial.assert_not_called()
        result = self.study("ignored", policy=base_policy)
        self.assertEqual(result["status"], "failed")
        self.assertIn("diagnostic", result["reason"])
        self.confirm.assert_not_called()

    def test_redesign_replaces_old_diagnostic_inputs(self):
        def screen(stage, view):
            if stage == "evidence" and "feedback" not in view:
                return dict(level=4, concern="The control missed a group", refs=REFS[stage])
            answer = review(stage, view)
            if stage == "experiment" and "feedback" in view:
                answer["diagnostic"]["inputs"] = {"group": "revised"}
            return answer

        def revise(phase, view):
            answer = policy(phase, view)
            if phase == "argue":
                answer["route"] = "design"
            return answer

        result = self.study(screen=screen, policy=revise)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(
            [
                call.args[0]["comment"]["diagnostic"]["inputs"]
                for call in self.diagnostic.call_args_list
            ],
            [{"group": "delayed"}, {"group": "revised"}],
        )
        self.assertEqual(len(result["dossiers"]["reverse"]["diagnostics"]), 1)

    def test_superseded_selection_check_allows_a_fresh_one_after_remeasurement(self):
        def screen(stage, view):
            if stage == "hypothesis":
                return dict(
                    comparison(stage, view), level=2, claim="Stable", concern="Delayed updates"
                )
            return approve(stage, view)

        def audit(stage, view):
            if stage == "selection":
                if not view["diagnostics"]:
                    return request_losses(stage, view)
                if "feedback" not in view:
                    return dict(level=4, concern="Check denominator", refs=["measurement.value"])
            return resolve(stage, view)

        def revise(phase, view):
            answer = policy(phase, view)
            if phase == "argue":
                answer["route"] = "measure"
            return answer

        result = self.study(screen=screen, audit=audit, policy=revise)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(self.diagnostic.call_count, 2)
        self.trial.assert_called_once()

    def test_confirming_a_diagnostic_claim_requires_its_evidence(self):
        def unsupported(stage, view):
            response = resolve(stage, view)
            if stage == "selection":
                response["responses"][0].update(resolution="resolved", refs=["measurement.value"])
            return response

        result = self.study(audit=unsupported)
        self.assertEqual(result["status"], "failed")
        self.confirm.assert_not_called()

    def test_no_diagnostic_during_hypothesis_and_no_repeated_selection_request(self):
        self.assertEqual(self.study("early", screen=request_losses)["status"], "failed")
        self.trial.assert_not_called()

        def repeated(stage, view):
            if stage == "selection":
                return request_losses(stage, view)
            return resolve(stage, view)

        result = self.study("late", audit=repeated)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(self.diagnostic.call_count, 2)
        self.confirm.assert_not_called()

    def test_challenge_can_be_answered_but_proved_violation_cannot_be_waived(self):
        def answer(phase, view):
            response = policy(phase, view)
            if phase == "argue":
                return dict(
                    response,
                    route="proceed",
                    refs=REFS[view["stage"]],
                    reason="The original timestamps precede the cutoff",
                )
            return response

        def question(stage, view):
            if stage == "experiment":
                return dict(level=level, refs=["design.protocol"], concern="Possible leakage")
            return approve(stage, view)

        for level, expected in ((4, "recommended"), (5, "failed")):
            result = self.study(str(level), policy=answer, screen=question)
            self.assertEqual(result["status"], expected)
        self.confirm.assert_called_once()
        self.trial.assert_called_once()

    def test_measurement_repair_preserves_open_claims_for_new_selection(self):
        def check(stage, view):
            if stage == "selection" and "feedback" not in view:
                return dict(level=4, concern="Check the denominator", refs=["measurement.value"])
            return resolve(stage, view)

        def screen(stage, view):
            if stage == "evidence" and "feedback" not in view:
                return dict(
                    comparison(stage, view),
                    level=2,
                    claim="Improves every reading",
                    concern="A pooled gain can conceal reversals",
                )
            return approve(stage, view)

        def revise(phase, view):
            answer = policy(phase, view)
            if phase == "argue":
                answer["route"] = "measure"
            return answer

        auditor = Mock(side_effect=check)
        result = self.study(policy=revise, screen=screen, audit=auditor)
        self.assertEqual(result["status"], "recommended")
        self.assertEqual([s for (s, v), _ in auditor.call_args_list].count("selection"), 2)
        self.assertEqual(result["dossiers"]["reverse"]["comments"][0]["status"], "qualified")
        self.trial.assert_called_once()

    def test_audit_cannot_see_or_double_the_requested_diagnostic(self):
        auditor = Mock(side_effect=review)
        result = self.study(audit=auditor, audit_rate=1)
        self.assertEqual(result["status"], "recommended")
        self.assertEqual(auditor.call_args_list[1].args[1]["comments"], [])
        comments = result["dossiers"]["reverse"]["comments"]
        self.assertEqual([c["diagnostic_status"] for c in comments], ["completed", "skipped"])
        self.assertEqual([c["status"] for c in comments], ["qualified", "qualified"])
        self.diagnostic.assert_called_once()

    def test_withdrawn_evidence_defers_only_its_dependents(self):
        def choose(phase, view):
            if phase == "discover" and "result_reverse" in view["facts"]:
                return {
                    "proposals": [
                        dict(IDEA, id="child", observation="result_reverse"),
                        dict(IDEA, id="rival"),
                    ]
                }
            if phase == "prioritize" and "reverse" in view["completed"]:
                if not view["queue"]:
                    return dict(
                        next="discover",
                        reason="Consider a new direction",
                        diagnostic_impacts=policy(phase, view)["diagnostic_impacts"],
                    )
                return dict(next="finish", nomination="reverse", reason="Prefer this result")
            return policy(phase, view)

        def audit(stage, view):
            if stage == "selection" and view["proposal"]["id"] == "reverse":
                return dict(level=5, refs=["measurement.value"], concern="Invalid denominator")
            return resolve(stage, view)

        result = self.study(policy=choose, audit=audit)
        self.assertEqual(result["nomination"], "rival")
        self.assertEqual(list(result["deferred"]), ["child"])
        self.assertNotIn("result_reverse", result["facts"])
        self.assertEqual(self.trial.call_count, 2)
        self.confirm.assert_called_once()

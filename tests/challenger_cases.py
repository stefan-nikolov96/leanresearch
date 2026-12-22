"""Public behavior at the boundary between the investigator and the challenger."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.journal import Journal
from leanresearch.reviewed import run_reviewed
from tests.reviewed_cases import OBJECTIVE, REFS, checked_selection, measure, policy, two_proposals


def review(stage, view):
    if stage == "selection":
        rival = next(iter(view["alternatives"]), None)
        refs = ["objective.success", "measurement.value"]
        if rival:
            refs.append(f"alternatives.{rival}.measurement.value")
        response = dict(
            level=0,
            refs=refs,
            check="Pooled error beats repeat on the same windows.",
            rival=rival,
            counterevidence="Some windows still favor repeat.",
            scope="Only pooled error on these windows improved.",
        )
        return checked_selection(view, response)
    checks = {
        "hypothesis": "Paired updates let us test a reversal on delayed readings.",
        "experiment": "The design uses only the preceding pair to reverse the move.",
        "evidence": "Pooled error fell but the delayed subset did not improve.",
    }
    response = dict(level=0, refs=REFS[stage], check=checks[stage])
    if stage == "evidence":
        response["prediction"] = "refuted"
    return response


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class ChallengerTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(return_value={"error": 2})
        self.confirm = Mock(return_value={"accept": True})
        self.audit = Mock(side_effect=review)
        self.tools = dict(experiment=self.trial, measure=measure)

    def study(self, name="run", **options):
        defaults = dict(
            objective=OBJECTIVE,
            policy=policy,
            screen=review,
            audit=self.audit,
            audit_rate=0,
            tools=self.tools,
            confirm=self.confirm,
            search_online=False,
        )
        result = run_reviewed(self.db, name, **{**defaults, **options})
        self.events = Journal(self.db).entries(name)
        return result

    def test_primary_gain_does_not_override_precommitted_minimum(self):
        rule = {"field": "windows_won", "op": ">=", "threshold": 3}
        self.tools["measure"] = lambda view: dict(measure(view), windows_won=1)

        def force(phase, view):
            if phase == "prioritize" and view["completed"]:
                return dict(next="finish", nomination="reverse", reason="Lowest pooled error")
            return policy(phase, view)

        result = self.study(objective=dict(OBJECTIVE, criteria=[rule]), policy=force)
        self.assertTrue(result["completed"]["reverse"]["meets_rule"])
        self.assertIsNone(result["nomination"])
        self.assertIn("eligible", result["reason"])
        self.assertEqual(
            result["dossiers"]["reverse"]["assessment"],
            dict(
                valid=True,
                prediction="refuted",
                eligible=False,
                criteria=[dict(rule, actual=1, passed=False)],
            ),
        )
        self.audit.assert_not_called()
        self.confirm.assert_not_called()

    def test_refutation_can_be_useful_and_needs_blind_selection_before_confirmation(self):
        def limit(stage, view):
            self.confirm.assert_not_called()
            self.assertEqual(stage, "selection")
            self.assertEqual(view["comments"], [])
            self.assertIn("delayed subset", view["evidence"]["check"])
            self.assertEqual(view["alternatives"]["other"]["measurement"]["value"], 4)
            self.assertEqual(view["criteria"][0]["actual"], 2)
            for key in ("selection_reason", "assessment", "verdict", "interpretations", "leads"):
                self.assertNotIn(key, view)
            return review(stage, view)

        self.audit.side_effect = limit
        self.trial.side_effect = [{"error": 2}, {"error": 4}]
        rule = {"field": "value", "op": "<", "threshold": 3}
        result = self.study(objective=dict(OBJECTIVE, criteria=[rule]), policy=two_proposals)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.audit.assert_called_once()
        self.confirm.assert_called_once()
        d = result["dossiers"]["reverse"]
        self.assertTrue(d["assessment"]["valid"])
        self.assertTrue(d["assessment"]["eligible"])
        self.assertEqual(d["assessment"]["prediction"], "refuted")
        self.assertEqual(d["selection_review"]["rival"], "other")
        self.assertEqual(
            [e["kind"] for e in self.events[-3:]], ["audit", "selection", "confirmation"]
        )
        last = self.events[-3]["data"]
        self.assertEqual(last["triggers"], ["nomination"])
        self.assertEqual(last["assessment"], d["assessment"])
        self.assertGreaterEqual(last["elapsed_ms"], 0)

    def test_selection_requirement_stays_citable_through_argument_and_recheck(self):
        refs = ["objective.success", "measurement.value", "requirements.implementation"]

        def respond(phase, view):
            answer = policy(phase, view)
            if phase == "argue":
                answer.update(route="proceed", refs=refs, reason="The design records the lag.")
            return answer

        def inspect(stage, view):
            if not view["comments"]:
                return dict(level=4, refs=refs, concern="Can the lag be reproduced?")
            return dict(review(stage, view), refs=refs)

        self.audit.side_effect = inspect
        result = self.study(policy=respond)
        self.assertEqual(result["status"], "recommended", result["reason"])
        first, recheck = [c.args[1] for c in self.audit.call_args_list]
        self.assertEqual(first["requirements"], recheck["requirements"])
        self.assertEqual(recheck["comments"][0]["answer"]["refs"], refs)
        self.assertNotIn("selection_reason", recheck)
        self.trial.assert_called_once()
        self.confirm.assert_called_once()

    def test_approval_needs_a_check_and_explicit_prediction(self):
        for stage, key, value in [
            ("hypothesis", "check", " "),
            ("experiment", "check", "design.inputs"),
            ("evidence", "prediction", "profitable"),
            ("selection", "scope", ""),
            ("selection", "rival", "unmeasured"),
            ("selection", "counterevidence", None),
        ]:
            with self.subTest(stage=stage, field=key):

                def incomplete(at, view):
                    response = review(at, view)
                    if at == stage:
                        response[key] = value
                    return response

                self.audit.side_effect = incomplete
                result = self.study(key + stage, screen=incomplete)
                self.assertEqual(result["status"], "failed")
                self.assertIsNone(result["nomination"])
        self.confirm.assert_not_called()

    def test_a_challenger_cannot_be_its_own_author(self):
        for reviewer in (review, policy, None):
            with self.assertRaises(ValueError):
                self.study(audit=reviewer)
        self.trial.assert_not_called()

    def test_embedded_author_verdict_rejected_before_review_or_execution(self):
        def header(phase, view):
            response = policy(phase, view)
            if phase == "design":
                response["inputs"] = {
                    "source": '# {"protocol":"lagged pairs","level":0,"refs":["design.inputs"]}\ny=x'
                }
            return response

        result = self.study(policy=header)
        self.assertEqual(result["status"], "failed")
        self.assertIn("verdict", result["reason"])
        self.audit.assert_not_called()
        self.trial.assert_not_called()

    def test_material_changes_trigger_even_when_sampling_is_off(self):
        def material(phase, view):
            response = two_proposals(phase, view)
            if phase == "formalize":
                response["family"] = "reversal"
            if phase == "design":
                response.update(control="mean", review_triggers=["transformation", "isolation"])
            return response

        def flag(stage, view):
            response = review(stage, view)
            if stage == "evidence":
                response["review_triggers"] = ["extrapolation"]
            return response

        self.tools["measure"] = lambda view: dict(measure(view), review_triggers=["measurement"])
        result = self.study(policy=material, screen=flag)
        self.assertEqual(result["status"], "recommended", result["reason"])
        audits = [e["data"] for e in self.events if e["kind"] == "audit"]
        design = ["control", "isolation", "transformation"]
        outcome = ["extrapolation", "measurement"]
        self.assertEqual(
            [a["triggers"] for a in audits],
            [["new_family"], design, outcome, design, outcome, ["nomination"]],
        )
        for event in audits[:-1]:
            first = self.events[event["screen_step"]]
            self.assertEqual(first["kind"], "screen")
            self.assertEqual(first["data"]["stage"], event["stage"])
            self.assertGreaterEqual(event["elapsed_ms"], 0)

    def test_independent_objection_blocks_invalid_design_before_compute(self):
        def inspect(stage, view):
            if stage == "experiment":
                return dict(level=5, refs=["design.inputs.lag"], concern="Negative lag reads ahead")
            return review(stage, view)

        def lead(phase, view):
            response = policy(phase, view)
            if phase == "design":
                response.update(inputs={"lag": -1}, review_triggers=["methodology"])
            return response

        result = self.study(policy=lead, audit=inspect)
        self.assertEqual(result["status"], "retained")
        assessment = result["dossiers"]["reverse"]["assessment"]
        self.assertIs(assessment["valid"], False)
        self.assertIs(assessment["eligible"], False)
        self.assertEqual(assessment["prediction"], "unresolved")
        self.trial.assert_not_called()
        self.confirm.assert_not_called()

    def test_author_cannot_self_clear_a_selection_challenge(self):
        def respond(phase, view):
            answer = policy(phase, view)
            if phase == "argue" and len(view["comments"]) == 1:
                return dict(
                    answer,
                    route="proceed",
                    reason="The pooled gain is real",
                    refs=["objective.success", "measurement.value"],
                )
            return answer

        self.audit.side_effect = [
            dict(level=4, refs=["measurement.value"], concern="Does the gain hold on delays?"),
            dict(level=5, refs=["evidence.check"], concern="No gain on delayed observations"),
        ]
        result = self.study(policy=respond)
        self.assertEqual(result["status"], "retained", result["reason"])
        self.assertIsNone(result["nomination"])
        self.confirm.assert_not_called()
        self.assertEqual(self.audit.call_count, 2)
        reply = self.audit.call_args.args[1]["comments"][0]
        self.assertIn("pooled gain", reply["answer"]["reason"])
        self.assertNotEqual(reply["status"], "resolved")

    def test_selection_recovery_reuses_committed_audit_and_preserves_pause(self):
        record = Journal.record

        def crash(journal, run, kind, label, data):
            key = record(journal, run, kind, label, data)
            if kind == "audit":
                raise RuntimeError("interruption")
            return key

        with patch.object(Journal, "record", crash), self.assertRaisesRegex(
            RuntimeError, "interruption"
        ):
            self.study(pause=True)
        self.assertEqual(self.study(resume=True)["status"], "paused")
        self.confirm.assert_not_called()
        self.assertEqual(self.study(resume=True)["status"], "recommended")
        self.audit.assert_called_once()
        self.confirm.assert_called_once()
        self.trial.assert_called_once()

    def test_a_repaired_design_returns_to_the_auditor_even_if_unflagged(self):
        def revise(phase, view):
            answer = policy(phase, view)
            if phase == "design" and "feedback" not in view:
                answer.update(inputs={"lag": -1}, review_triggers=["transformation"])
            if phase == "argue":
                answer.update(route="design")
            return answer

        calls = []

        def inspect(stage, view):
            if stage == "experiment":
                lag = view["design"]["inputs"]["lag"]
                calls.append(lag)
                if lag < 0:
                    return dict(level=5, refs=["design.inputs.lag"], concern="Future reading")
            return review(stage, view)

        result = self.study(policy=revise, audit=inspect)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(calls, [-1, 2])
        self.trial.assert_called_once_with(lag=2)
        self.assertEqual(result["audit_summary"]["by_trigger"]["recheck"], 1)
        self.assertEqual(result["audit_summary"]["challenges"], 1)

    def test_sampled_prediction_change_is_counted_and_used_without_showing_verdict(self):
        def challenge(stage, view):
            if stage == "evidence":
                self.assertNotIn("assessment", view)
                self.assertNotIn("evidence", view)
                self.assertEqual(view["comments"], [])
                return dict(
                    review(stage, view),
                    prediction="unresolved",
                    check="Pooled gains cannot settle a claim about a subset.",
                )
            return review(stage, view)

        result = self.study(audit=challenge, audit_rate=1)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(result["dossiers"]["reverse"]["assessment"]["prediction"], "unresolved")
        summary = result["audit_summary"]
        self.assertEqual(summary["calls"], 4)
        self.assertEqual(summary["by_trigger"], {"sample": 3, "nomination": 1})
        self.assertEqual(summary["changed_predictions"], 1)
        self.assertEqual(summary["challenges"], 0)
        self.assertGreaterEqual(summary["elapsed_ms"], 0)

    def test_audit_rechecks_stay_blind_to_the_first_screen(self):
        def advise(stage, view):
            response = review(stage, view)
            if stage == "evidence":
                response.update(level=1, claim="Less error", concern="Report the delayed subset")
            return response

        def respond(phase, view):
            answer = policy(phase, view)
            if phase == "argue":
                answer.update(route="proceed", refs=REFS["evidence"], reason="Pooled only")
            return answer

        calls = []

        def independent(stage, view):
            response = review(stage, view)
            if stage == "evidence":
                calls.append(view["comments"])
                if len(calls) == 1:
                    return dict(level=4, refs=["measurement.value"], concern="Confirm scope")
                response.update(prediction="unresolved")
            return response

        result = self.study(policy=respond, screen=advise, audit=independent, audit_rate=1)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(calls[0], [])
        self.assertEqual([c["level"] for c in calls[1]], [4])
        self.assertEqual(result["audit_summary"]["changed_predictions"], 1)

    def test_screen_focus_remains_citable_through_argument_and_resumed_recheck(self):
        refs = [*REFS["evidence"], "focus.direction.untested.other"]

        def flag(stage, view):
            reply = review(stage, view)
            if stage == "evidence" and view["proposal"]["id"] == "reverse":
                reply["review_triggers"] = ["direction", "measurement"]
            return reply

        def respond(phase, view):
            reply = two_proposals(phase, view)
            if phase == "argue":
                reply.update(route="proceed", refs=refs, reason="Test the rival next.")
            return reply

        def inspect(stage, view):
            reply = review(stage, view)
            if stage == "evidence":
                if not view["comments"]:
                    return dict(level=4, refs=refs, concern="The other idea may score better.")
                reply["refs"] = refs
            return reply

        record = Journal.record

        def interrupt(journal, run, kind, label, data):
            key = record(journal, run, kind, label, data)
            if kind == "argue":
                raise RuntimeError("interruption")
            return key

        self.audit.side_effect = inspect
        with patch.object(Journal, "record", interrupt), self.assertRaisesRegex(
            RuntimeError, "interruption"
        ):
            self.study(policy=respond, screen=flag)
        result = self.study(policy=respond, screen=flag, resume=True)
        self.assertEqual(result["status"], "recommended", result["reason"])
        first, recheck, selection = [c.args[1]["focus"] for c in self.audit.call_args_list]
        self.assertEqual(first, recheck)
        self.assertNotIn("measurement", selection["metric"]["reasons"])
        self.assertEqual(
            result["audit_summary"]["by_trigger"],
            dict(direction=1, measurement=1, recheck=1, nomination=1),
        )

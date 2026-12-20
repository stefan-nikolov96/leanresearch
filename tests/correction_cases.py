"""Interactive review corrections preserve evidence and the original callback index."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from leanresearch.journal import Journal
from leanresearch.reviewed import run_reviewed
from tests.reviewed_cases import OBJECTIVE, approve, audit, measure, note, policy, qualify


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class CorrectionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(return_value={"error": 2})
        self.score = Mock(side_effect=measure)
        self.confirm = Mock(return_value={"accept": True})

    def study(self, **overrides):
        settings = dict(
            objective=OBJECTIVE,
            policy=policy,
            screen=approve,
            audit=audit,
            audit_rate=0,
            tools=dict(experiment=self.trial, measure=self.score),
            confirm=self.confirm,
            interactive=True,
        )
        return run_reviewed(self.db, "trial", **{**settings, **overrides})

    def test_correct_incomplete_selection_without_leaking_its_side_effects(self):
        def screen(stage, view):
            if stage == "evidence":
                return note(stage, 2, "Pooled error may conceal losses on delayed readings.", view)
            return approve(stage, view)

        def review(stage, view):
            reply = audit(stage, view)
            if reviewer.call_count == 1:
                # Valid new observations are processed before checking the missing response.
                reply.update(
                    level=1,
                    claim="Benefits persist overnight.",
                    concern="Night shifts were rare.",
                    opportunities=[
                        dict(
                            id="night",
                            observation="trace",
                            contrast="Night shifts",
                            test="Compare by shift",
                        )
                    ],
                )
            else:
                reply["responses"] = [qualify(view["comments"][0])]
            return reply

        reviewer = Mock(side_effect=review)
        settings = dict(screen=screen, audit=reviewer)
        paused = self.study(**settings)
        self.assertEqual(paused["status"], "paused")
        pending = paused["pending_review"]
        self.assertEqual(pending["phase"], "audit")
        self.assertEqual(pending["step"], paused["callbacks"] + 1)
        self.assertNotIn("selection_reason", pending["view"])
        self.assertIsNone(paused["nomination"])
        self.assertFalse(paused["opportunities"])
        (attempt,) = pending["attempts"]
        self.assertIn("Unanswered selection concern", attempt["error"])
        self.assertEqual(attempt["result"]["opportunities"][0]["id"], "night")
        self.confirm.assert_not_called()

        final = self.study(resume=True, **settings)
        self.assertEqual(final["status"], "recommended")
        self.assertFalse(final["opportunities"])
        (comment,) = final["dossiers"]["reverse"]["comments"]
        self.assertEqual(comment["status"], "qualified")
        log = Journal(self.db).entries("trial")
        effective = log[pending["step"]]["data"]
        self.assertEqual(effective["invalid_attempts"], [attempt])
        self.assertEqual(effective["result"]["responses"], [qualify(comment)])
        self.assertEqual(self.study(resume=True, **settings), final)
        self.assertEqual(Journal(self.db).entries("trial"), log)
        self.assertEqual(reviewer.call_args_list, [call("selection", pending["view"])] * 2)
        self.trial.assert_called_once()
        self.score.assert_called_once()
        self.confirm.assert_called_once()

    def test_multiple_attempts_survive_restart_and_a_crash_after_the_corrected_write(self):
        first = self.study(audit=lambda s, v: None, pause=True)["pending_review"]
        inspector = Mock(side_effect=AssertionError("Inspection submitted a new review"))
        inspected = self.study(resume="inspect", audit=inspector)
        self.assertEqual(inspected["pending_review"], first)
        inspector.assert_not_called()
        with self.assertRaisesRegex(ValueError, "incompatible"):
            self.study(resume=True, interactive=False)
        second = self.study(audit=lambda s, v: {"level": 9}, resume=True)["pending_review"]
        self.assertEqual(first["step"], second["step"])
        self.assertEqual(first["view"], second["view"])
        attempts = second["attempts"]
        self.assertEqual([a["result"] for a in attempts], [None, {"level": 9}])
        self.assertEqual(first["attempts"], attempts[:1])

        record = Journal.record

        def interrupt(journal, run, kind, label, data):
            record(journal, run, kind, label, data)
            if kind == "audit":
                raise RuntimeError("interrupted")

        reviewer = Mock(side_effect=audit)
        with patch.object(Journal, "record", interrupt), self.assertRaisesRegex(
            RuntimeError, "interrupted"
        ):
            self.study(resume=True, audit=reviewer)
        with self.assertRaisesRegex(ValueError, "committed"):
            self.study(resume="inspect", audit=reviewer)
        frozen = self.study(resume=True, audit=reviewer)
        self.assertEqual(frozen["status"], "paused")
        self.assertNotIn("pending_review", frozen)
        self.assertEqual(frozen["nomination"], "reverse")
        self.assertEqual(self.study(resume="inspect", audit=reviewer), frozen)
        self.confirm.assert_not_called()
        final = self.study(resume=True, audit=reviewer)
        self.assertEqual(final["status"], "recommended")
        self.assertEqual(final["callbacks"], first["step"])
        log = Journal(self.db).entries("trial")
        decision = log[first["step"]]["data"]
        self.assertEqual(decision["invalid_attempts"], attempts)
        self.assertEqual(final["audit_summary"]["calls"], 1)
        self.assertAlmostEqual(
            final["audit_summary"]["elapsed_ms"],
            decision["elapsed_ms"] + sum(a["elapsed_ms"] for a in attempts),
        )
        reviewer.assert_called_once()
        self.trial.assert_called_once()
        self.score.assert_called_once()
        self.confirm.assert_called_once()

    def test_pilot_retry_keeps_the_required_fact_and_never_reruns_the_pilot(self):
        pilot = Mock(return_value={"timing": "before forecast"})
        settings = dict(
            tools=dict(experiment=self.trial, measure=self.score, pilot=pilot),
            audit_rate=1,
        )

        def review(stage, view):
            if stage == "hypothesis" and "pilot" not in view:
                return dict(verdict="INCONCLUSIVE", concern="Check timing")
            return audit(stage, view)

        paused = self.study(audit=review, **settings)
        pending = paused["pending_review"]
        self.assertEqual(
            pending["required_refs"], [["facts.trace"], ["formalization.claim"], ["pilot.timing"]]
        )
        self.assertEqual(pending["view"]["pilot"], pilot.return_value)
        self.trial.assert_not_called()

        def corrected(stage, view):
            reply = audit(stage, view)
            if stage == "hypothesis":
                self.assertEqual(view, pending["view"])
                reply["refs"] = [*reply["refs"], "pilot.timing"]
            return reply

        final = self.study(audit=corrected, resume=True, **settings)
        self.assertEqual(final["status"], "recommended", final["reason"])
        pilot.assert_called_once()
        self.trial.assert_called_once()
        self.score.assert_called_once()

    def test_correction_can_be_a_scientific_challenge(self):
        paused = self.study(screen=lambda s, v: {"level": 4})
        self.assertEqual(paused["status"], "paused")
        challenge = dict(level=4, refs=["formalization.claim"], concern="Unsupported domain")
        result = self.study(screen=lambda s, v: challenge, resume=True)
        self.assertEqual(result["status"], "retained")
        self.assertIn("reverse", result["rejected"])
        self.assertEqual(result["dossiers"]["reverse"]["comments"][0]["level"], 4)
        self.trial.assert_not_called()
        self.confirm.assert_not_called()

    def test_a_reviewer_exception_is_not_a_malformed_submission(self):
        failed = self.study(screen=Mock(side_effect=ValueError("connection closed")))
        self.assertEqual(failed["status"], "failed")
        self.assertNotIn("pending_review", failed)
        self.assertEqual(self.study(resume=True), failed)
        self.trial.assert_not_called()

    def test_an_invalid_family_is_the_researchers_error(self):
        def invalid(phase, view):
            reply = policy(phase, view)
            if phase == "formalize":
                reply["family"] = ""
            return reply

        screen = Mock(side_effect=approve)
        result = self.study(policy=invalid, screen=screen)
        self.assertEqual(result["status"], "failed")
        self.assertIn("family", result["reason"])
        screen.assert_not_called()

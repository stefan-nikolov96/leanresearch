"""Exercise the reviewed workflow and its local checkpoint boundary."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from benchmarks.protocol import run as run_protocol
from leanresearch.journal import Journal
from leanresearch.reviewed import run_reviewed

# Collect the reviewed workflow cases in the optional graph suite.
from tests.branch_cases import BranchTests as BranchTests
from tests.challenger_cases import ChallengerTests as ChallengerTests
from tests.checkpoint_cases import CheckpointTests as CheckpointTests
from tests.correction_cases import CorrectionTests as CorrectionTests
from tests.diagnostic_cases import DiagnosticTests as DiagnosticTests
from tests.direction_cases import DirectionTests as DirectionTests
from tests.direct_cases import DirectEvidenceTests as DirectEvidenceTests
from tests.duplicate_citation_cases import DuplicateCitationTests as DuplicateCitationTests
from tests.exploration_cases import ExplorationTests as ExplorationTests
from tests.framing_cases import FramingTests as FramingTests
from tests.prompt_execution_cases import PromptExecutionTests as PromptExecutionTests
from tests.hypothesis_cases import HypothesisTests as HypothesisTests
from tests.invariant_cases import WorkflowContracts as WorkflowContracts
from tests.metric_cases import MetricTests as MetricTests
from tests.metric_cases import ReviewContractTests as ReviewContractTests
from tests.objection_cases import ObjectionPilotTests as ObjectionPilotTests
from tests.opportunity_cases import OpportunityTests as OpportunityTests
from tests.plan_cases import PlanTests as PlanTests
from tests.search_cases import SearchTests as SearchTests
from tests.study_cases import StudyTests as StudyTests
from tests.reviewed_cases import (
    OBJECTIVE,
    ReviewedTests as ReviewedTests,
    approve,
    audit,
    measure,
    policy,
)


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class RecoveryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.compare = Mock(return_value={"error": 2})
        self.confirm = Mock(return_value={"accept": True})

    def investigate(self, run_id="trial", **settings):
        return run_reviewed(
            self.db,
            run_id,
            objective=OBJECTIVE,
            policy=policy,
            screen=approve,
            audit=audit,
            audit_rate=0,
            tools={"experiment": self.compare, "measure": measure},
            confirm=self.confirm,
            **settings,
        )

    def test_interruption_before_first_journal_write_preserves_pause(self):
        with patch.object(Journal, "record", side_effect=RuntimeError("power loss")):
            with self.assertRaisesRegex(RuntimeError, "power loss"):
                self.investigate(pause=True)
        self.assertEqual(self.investigate(resume=True)["status"], "paused")
        self.confirm.assert_not_called()
        with self.assertRaisesRegex(ValueError, "already exists"):
            self.investigate()
        self.assertEqual(self.investigate(resume=True)["status"], "recommended")
        self.compare.assert_called_once()
        self.confirm.assert_called_once()

    def test_confirmation_error_cannot_promote_or_reenter_search(self):
        for run, error in [("unavailable", OSError("panel unavailable")), ("invalid", None)]:
            with self.subTest(run=run):
                self.confirm.side_effect = error
                self.confirm.return_value = {"accept": "no"}
                first = self.investigate(run)
                self.assertEqual(first["status"], "retained")
                self.assertIsNone(first["solution"])
                self.assertIn("error", first["confirmation"])
                self.confirm.side_effect = None
                self.confirm.return_value = {"accept": True}
                self.assertEqual(self.investigate(run, resume=True), first)
                self.compare.assert_called_once()
                self.confirm.assert_called_once()
                self.compare.reset_mock()
                self.confirm.reset_mock()


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class ProtocolTests(unittest.TestCase):
    def test_decisions_and_execution_boundaries(self):
        for case, winner, trials, reviews in [
            ("reject", None, [], 0),
            ("choose", "clip", ["direct", "clip"], 2),
            ("happy", "clip", ["clip"], 1),
        ]:
            with self.subTest(case=case):
                result = run_protocol(case)
                self.assertEqual(result["winner"], winner)
                self.assertEqual(result["status"], "recommended" if winner else "retained")
                self.assertEqual(result["experiments"], trials)
                self.assertEqual(result["confirmed"], [winner] if winner else [])
                self.assertEqual(result["audits"], reviews)
                self.assertEqual(result["rejected"], [] if winner else ["double"])
                if winner:
                    self.assertEqual(result["scores"][winner], 0)
                split = run_protocol(case, split=True)
                for key in ("status", "winner", "experiments", "confirmed", "scores", "audits"):
                    self.assertEqual(result[key], split[key], key)
                self.assertLess(result["decisions"], split["decisions"])
                self.assertLess(result["in"] + result["out"], split["in"] + split["out"])

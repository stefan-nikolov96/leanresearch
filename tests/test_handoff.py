import hashlib
from pathlib import Path
import tempfile
import unittest

from leanresearch.journal import Journal
from leanresearch.projects import Project, catalog


BRIEF = dict(
    approach="Compare a linear correction with persistence.",
    representation="Add one fifth of the change over two intervals.",
    assumptions="Three equally spaced observations.",
    validation="Lower held-out mean absolute error across the pooled gauges.",
    limitations="Individual gauges can regress.",
    implementation="Use the same observation order as the reference function.",
    acceptance_tests="Replay matched origins and check the sensitivity bound.",
    evidence=["report"],
)


class HandoffTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.root = home / "projects"
        self.project = Project(self.root, "gauges")
        self.base = self.project.create("Gauges")
        self.project.problem(
            "errors",
            objective="Lower forecast error",
            constraints="Causal inputs",
            acceptance="Beat persistence",
        )
        self.work = home / "workspace"
        self.work.mkdir()
        (self.work / "scores.csv").write_text("private measurement")
        self.log = Journal(self.work / "study.db")

    def reviewed(self):
        self.log.record("test", "research", "objective", {})
        self.project.investigate(
            "paired",
            "Does the correction help?",
            problem="errors",
            work=self.work,
            artifacts={"report": "scores.csv"},
            runs={"B": dict(record="study.db", journal="study.db", run_id="test")},
        )

    def select(self, name="two"):
        self.log.record(
            "test",
            "audit",
            "review",
            dict(stage="selection", proposal=name, next="freeze", error=None),
        )
        self.log.record(
            "test",
            "selection",
            "freeze",
            dict(nomination=name, status="unconfirmed" if name else "retained"),
        )

    def test_existing_catalog_and_new_problem_without_solutions(self):
        self.project.investigate("legacy", "Before grouping")
        self.project.investigate("new", "Explore?", problem="errors")
        self.assertEqual(self.project.describe()["investigations"]["new"]["proposals"], {})
        with self.assertRaises(ValueError):
            self.project.propose("legacy", "invalid", BRIEF)
        with self.assertRaises(ValueError):
            self.project.investigate("unlinked", "?", problem="missing")
        self.assertFalse((self.base / "investigations/unlinked").exists())
        self.assertIn("errors", catalog(self.root, check=True)["gauges"]["problems"])

    def test_manual_handoff_is_scoped_and_keeps_the_program_reference(self):
        program = self.work / "model.py"
        program.write_text("raise AssertionError()")
        trial = dict(
            program="model.py",
            result="scores.csv",
            sha256=hashlib.sha256(program.read_bytes()).hexdigest(),
        )
        self.project.investigate(
            "plain",
            "Test",
            problem="errors",
            work=self.work,
            runs={"A": dict(record="scores.csv", experiments={"trial": trial})},
            artifacts={"report": "scores.csv", "unrelated": "model.py"},
        )
        doc = dict(BRIEF, run="A", experiment="trial")
        self.project.propose("plain", "linear", doc)
        packet = self.project.handoff("plain", "linear")
        self.assertEqual(packet["basis"], "host")
        self.assertEqual(packet["problem"]["objective"], "Lower forecast error")
        self.assertEqual(packet["experiment"], trial)
        self.assertEqual(packet["evidence"], {"report": "scores.csv"})
        self.assertNotIn("private measurement", str(packet))
        with self.assertRaises(FileExistsError):
            self.project.propose("plain", "linear", doc)
        program.write_text("changed")
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            self.project.handoff("plain", "linear")

    def test_only_the_reviewed_frozen_choice_can_be_confirmed(self):
        self.reviewed()
        self.select()
        doc = dict(BRIEF, run="B", candidate="two")
        self.project.propose("paired", "linear", doc)
        with self.assertRaisesRegex(ValueError, "confirmation"):
            self.project.handoff("paired", "linear")
        self.log.record("test", "confirmation", "confirm", dict(accept=True, private="hidden"))
        packet = self.project.handoff("paired", "linear")
        self.assertEqual(packet["basis"], "confirmed")
        self.assertNotIn("hidden", str(packet))
        self.assertIn(
            "linear",
            catalog(self.root, check=True)["gauges"]["investigations"]["paired"]["proposals"],
        )

    def test_rejected_unselected_or_unsupported_claims(self):
        self.reviewed()
        self.select()
        self.log.record("test", "confirmation", "confirm", dict(accept=False))
        doc = dict(BRIEF, run="B", candidate="two")
        for edits in [
            dict(candidate="one"),
            dict(run="A"),
            dict(approach=""),
            dict(evidence=[]),
            dict(evidence=["unknown"]),
            dict(confirmed=True),
            dict(experiment="absent"),
        ]:
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                self.project.propose("paired", "bad", dict(doc, **edits))
        with self.assertRaises(ValueError):
            self.project.propose("paired", "bad", BRIEF)
        self.project.propose("paired", "declined", doc)
        with self.assertRaises(ValueError):
            self.project.handoff("paired", "declined")

    def test_no_nomination_is_a_valid_outcome(self):
        self.reviewed()
        self.select(None)
        with self.assertRaises(ValueError):
            self.project.propose("paired", "invented", dict(BRIEF, run="B", candidate="two"))
        catalog(self.root, check=True)

    def test_formal_evidence_does_not_require_a_program(self):
        bound = "Absolute input errors of at most 1 change the forecast by at most 6/5 + 1/5."
        (self.work / "proof.txt").write_text(bound)
        self.project.investigate(
            "proof",
            "A bound?",
            work=self.work,
            problem="errors",
            artifacts={"report": "proof.txt"},
        )
        self.project.propose("proof", "bound", dict(BRIEF, validation=bound))
        packet = self.project.handoff("proof", "bound")
        self.assertNotIn("experiment", packet)
        self.assertEqual(packet["basis"], "host")

    def test_only_a_successful_selection_audit_for_this_nominee_counts(self):
        self.reviewed()
        for change in [
            {"stage": "evidence"},
            {"proposal": "one"},
            {"next": "argue"},
            {"error": "failed"},
        ]:
            with self.subTest(change=change):
                audit = dict(stage="selection", proposal="two", next="freeze", error=None)
                self.log.record("test", "audit", "review", audit | change)
                self.log.record(
                    "test", "selection", "freeze", dict(nomination="two", status="unconfirmed")
                )
                self.log.record("test", "confirmation", "confirm", dict(accept=True))
                name = next(iter(change))
                self.project.propose("paired", name, dict(BRIEF, run="B", candidate="two"))
                with self.assertRaisesRegex(ValueError, "unaudited"):
                    self.project.handoff("paired", name)

    def test_missing_audit_and_truthy_flags_cannot_confirm(self):
        self.reviewed()
        self.log.record("test", "selection", "freeze", dict(nomination="two", status="unconfirmed"))
        self.log.record("test", "confirmation", "confirm", dict(accept=True))
        self.project.propose("paired", "linear", dict(BRIEF, run="B", candidate="two"))
        with self.assertRaisesRegex(ValueError, "unaudited"):
            self.project.handoff("paired", "linear")
        self.select()
        self.log.record("test", "confirmation", "confirm", dict(accept="yes"))
        with self.assertRaises(ValueError):
            self.project.handoff("paired", "linear")

    def test_problem_and_proposal_edits_are_checked(self):
        folder = self.project.investigate(
            "plain",
            "Question",
            problem="errors",
            work=self.work,
            artifacts={"report": "scores.csv"},
        )
        proposal = self.project.propose("plain", "linear", BRIEF)
        (proposal / "proposal.json").write_text("{}")
        with self.assertRaises(ValueError):
            self.project.describe()
        with self.assertRaises(ValueError):
            self.project.problem("../parent", objective="a", constraints="b", acceptance="c")
        with self.assertRaises(FileExistsError):
            self.project.problem("errors", objective="a", constraints="b", acceptance="c")
        self.assertTrue((folder / "investigation.json").is_file())

import json
from pathlib import Path
import tempfile
import unittest

from leanresearch.journal import Journal
from leanresearch.outcomes import feedback, summary
from leanresearch.projects import Project


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = Project(self.root / "projects", "lake")
        self.project.create("Lake")

    def test_followups_preserve_history_and_do_not_change_participant_inputs(self):
        folder = self.project.investigate("ice", "When will the ice melt?")
        before = self.project.describe()
        first = feedback(self.root, "lake", "ice", useful=True, note="Changed our sampling")
        later = feedback(self.root, "lake", "ice", implemented=False, useful=False)
        records = [
            json.loads(line) for line in (folder / "feedback.jsonl").read_text().splitlines()
        ]
        self.assertEqual(records, [first, later])
        self.assertEqual(self.project.describe(), before)
        self.assertEqual(list((folder / "work").iterdir()), [])
        self.project.investigate("rain", "How much precipitation?")
        report = summary(self.root)
        latest = report["investigations"][0]["feedback"]
        self.assertIs(latest["useful"], False)
        self.assertIs(latest["implemented"], False)
        self.assertEqual(latest["note"], "Changed our sampling")
        self.assertEqual(report["totals"]["investigations"], 2)
        self.assertEqual(report["totals"]["useful"], 0)
        self.assertEqual(report["totals"]["useful_answers"], 1)
        self.assertEqual(report["totals"]["implemented"], 0)
        self.assertEqual(report["totals"]["implemented_answers"], 1)

    def test_feedback_requires_an_existing_investigation_and_a_real_answer(self):
        folder = self.project.investigate("ice", "How early?")
        for fields in ({}, dict(note=" "), dict(useful=1), dict(implemented="no")):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                feedback(self.root, "lake", "ice", **fields)
        for name in ("unknown", "../ice"):
            with self.assertRaises(ValueError):
                feedback(self.root, "lake", name, useful=True)
        target = folder / "work" / "participant"
        (folder / "feedback.jsonl").symlink_to(target)
        with self.assertRaises(ValueError):
            feedback(self.root, "lake", "ice", useful=True)
        self.assertFalse(target.exists())

    def test_count_only_new_branch_evidence_and_keep_missing_worker_time_unknown(self):
        work = self.root / "study"
        run = work / "runs" / "one"
        run.mkdir(parents=True)
        record = dict(
            workflow="B", project="lake", investigation="ice", run_id="one", status="interrupted"
        )
        (run / "record.json").write_text(json.dumps(record))
        db = run / "study.sqlite"
        journal = Journal(db)
        timing = dict(external=True, turnaround_ms=7, execution_ms=None, waiting_ms=None)
        retry = dict(external=False, turnaround_ms=3, execution_ms=3, waiting_ms=0)
        for name, spec in [
            ("one", {}),
            ("branch", dict(origin=dict(root_run_id="one", callbacks=2))),
        ]:
            journal.record(name, "research", "init", spec)
            journal.record(
                name, "search", "limit", dict(timing=retry, retries=[dict(timing=retry)])
            )
            journal.record(name, "search", "same", dict(shared_step=1))
            journal.record(name, "experiment", "trial", dict(timing=timing))
        journal.record("other", "experiment", "unrelated", {})
        journal.record(
            "one",
            "discover",
            "claim",
            dict(
                result=dict(citations=[dict(impact="changed")], search_impact="One miss"),
                timing=timing,
                invalid_attempts=[dict(timing=timing)],
            ),
        )
        journal.record("branch", "audit", "blind review", dict(next="argue", timing=timing))
        journal.record("branch", "selection", "finish", dict(status="retained"))
        journal.record("one", "selection", "choice", dict(nomination="test", status="unconfirmed"))
        journal.record("one", "confirmation", "decision", dict(accept=True, private="sealed"))
        self.project.investigate(
            "ice",
            "Why?",
            work=work,
            runs={
                "one": dict(
                    record="runs/one/record.json", journal="runs/one/study.sqlite", run_id="one"
                )
            },
        )
        archived = Project(self.root / "projects", "archive")
        archived.create("Earlier tests")
        (work / "trial.py").write_text("raise AssertionError('must never execute')")
        archived.investigate("a", "Comparison?", work=work, runs={"A": dict(record="trial.py")})
        before = db.read_bytes()
        report = summary(self.root)
        self.assertEqual(db.read_bytes(), before)
        self.assertNotIn("sealed", json.dumps(report))
        self.assertEqual(report["totals"]["runs"], 2)
        self.assertEqual(report["archived"]["investigations"], 1)
        self.assertEqual(report["archived"]["journals"], 0)
        self.assertIsNone(report["archived"]["timing"]["turnaround_ms"])
        self.assertEqual(report["managed"], summary(self.root, "lake")["totals"])
        row = report["managed"]
        self.assertEqual(row["runs"], 1)
        self.assertEqual(row["searches"], 1)
        self.assertEqual(row["citations_changed"], 1)
        self.assertEqual(row["search_impact_notes"], 1)
        self.assertEqual(row["experiments"], 2)
        self.assertEqual(row["challenges"], 1)
        self.assertEqual(row["outcomes"], {"recommended": 1})
        self.assertEqual(row["timing"]["attempts"], 7)
        self.assertEqual(row["timing"]["turnaround_ms"], 41)
        self.assertIsNone(row["timing"]["execution_ms"])

    def test_registered_fork_has_its_own_outcome_and_only_counts_new_decisions(self):
        work = self.root / "study"
        file = work / "evidence.db"
        journal = Journal(file)
        runs = {}
        for name, spec in [
            ("root", {}),
            ("fork", dict(origin=dict(root_run_id="root", callbacks=1))),
        ]:
            runs[name] = dict(record=file.name, journal=file.name, run_id=name)
            journal.record(name, "research", "init", spec)
            proposal = dict(citation=dict(impact="confirmed"))
            journal.record(name, "discover", "proposal", dict(result=dict(proposals=[proposal])))
        journal.record("root", "selection", "finish", dict(status="retained"))
        journal.record(
            "fork",
            "discover",
            "invalid",
            dict(next="freeze", result=dict(citations=[dict(impact="changed")])),
        )
        journal.record("fork", "selection", "finish", dict(status="failed"))
        self.project.investigate("ice", "Why?", work=work, runs=runs)
        row = summary(self.root)["totals"]
        self.assertEqual(row["outcomes"], {"retained": 1, "failed": 1})
        self.assertEqual(row["citations_confirmed"], 1)
        self.assertEqual(row["citations_changed"], 0)

    def test_missing_journal_is_visible_and_never_initialized(self):
        work = self.root / "existing"
        work.mkdir()
        file = work / "study.db"
        Journal(file).record("one", "research", "init", {})
        self.project.investigate(
            "ice",
            "Why?",
            work=work,
            runs=dict(B=dict(record=file.name, journal=file.name, run_id="one")),
        )
        file.rename(self.root / "moved.db")
        row = summary(self.root)["totals"]
        self.assertEqual(row["journals"], 0)
        self.assertEqual(row["unreadable_journals"], 1)
        self.assertEqual(row["outcomes"], {"unknown": 1})
        self.assertFalse(file.exists())

    def test_standalone_gauge_journal_has_no_reviewed_outcome_or_timing(self):
        work = self.root / "standalone"
        file = work / "gauge.db"
        journal = Journal(file)
        journal.record("gauge", "discovery", "leads", [])
        journal.record("gauge", "experiment", "Development MAE", {"scores": {}})
        journal.record("gauge", "selection", "Locked before test", dict(p=2, q=3, metric="mae"))
        journal.record("gauge", "experiment", "Holdout comparison", {"scores": {}})
        self.project.investigate(
            "gauge",
            "How accurate?",
            work=work,
            runs=dict(test=dict(record=file.name, journal=file.name, run_id="gauge")),
        )
        result = summary(self.root)["archived"]
        self.assertEqual(result["experiments"], 2)
        self.assertEqual(result["outcomes"], {"unknown": 1})
        self.assertEqual(result["timing"]["attempts"], 0)
        self.assertIsNone(result["timing"]["execution_ms"])

    def test_legacy_record_paths_do_not_prove_managed_identity(self):
        work = self.root / "older"
        record = work / "runs/one/record.json"
        record.parent.mkdir(parents=True)
        record.write_text("[]")
        self.project.investigate(
            "ice", "Why?", work=work, runs=dict(one=dict(record="runs/one/record.json"))
        )
        identity = dict(workflow="B", project="lake", investigation="ice", run_id="one")
        for value in (
            [],
            dict(identity, project="other", status="recommended"),
            dict(identity, investigation="other", status="recommended"),
        ):
            with self.subTest(value=value):
                record.write_text(json.dumps(value))
                result = summary(self.root)
                self.assertEqual(result["managed"]["investigations"], 0)
                self.assertEqual(result["archived"]["outcomes"], {"unknown": 1})

    def test_unrecognized_fields_do_not_establish_confirmation_or_duration(self):
        work = self.root / "legacy"
        file = work / "study.db"
        journal = Journal(file)
        journal.record("one", "research", "init", {})
        journal.record("one", "discover", "other format", [])
        journal.record("one", "experiment", "test", dict(timing={"seconds": 2}))
        journal.record("one", "selection", "choice", dict(status="unconfirmed"))
        journal.record("one", "confirmation", "decision", dict(accept="false"))
        self.project.investigate(
            "ice",
            "Why?",
            work=work,
            runs=dict(one=dict(record=file.name, journal=file.name, run_id="one")),
        )
        result = summary(self.root)["totals"]
        self.assertEqual(result["outcomes"], {"unconfirmed": 1})
        self.assertEqual(result["timing"]["attempts"], 0)

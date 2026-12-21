import hashlib
import json
import sqlite3
from pathlib import Path
import tempfile
import unittest

from leanresearch.journal import Journal
from leanresearch.projects import Project, catalog


class ProjectTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.root = home / "projects"
        self.project = Project(self.root, "weather")
        self.base = self.project.create("Short forecasts")
        self.work = home / "existing study"
        self.work.mkdir()
        self.inputs = self.work / "splits.json"
        self.inputs.write_text("[]")
        self.project.dataset("spring", self.inputs, "Station split manifest")

    def test_existing_comparison_and_new_question_share_input(self):
        before = list(self.work.iterdir())
        first = self.project.investigate(
            "initial",
            "How accurate?",
            ["spring"],
            work=self.work,
            runs={"A": {"record": "splits.json"}, "B": {"record": "splits.json"}},
        )
        second = self.project.investigate("new", "How stable?", ["spring"])
        self.assertEqual(list(self.work.iterdir()), before)
        self.assertTrue((first / "work").samefile(self.work))
        self.assertFalse((second / "work").is_symlink())
        self.assertEqual(len(catalog(self.root, check=True)["weather"]["investigations"]), 2)
        view = self.project.describe("initial")
        self.assertEqual(list(view["investigations"]), ["initial"])
        self.assertEqual(list(view["investigations"]["initial"]["runs"]), ["A", "B"])
        self.inputs.write_text("[1]")
        self.assertIn("weather", catalog(self.root))
        with self.assertRaisesRegex(ValueError, "spring"):
            catalog(self.root, check=True)

    def test_linked_evidence_and_repeated_programs(self):
        db = self.work / "study.db"
        Journal(db).record("one", "experiment", "first", {"score": 4})
        result = self.work / "result"
        result.write_text("4")
        code = self.work / "trial.py"
        code.write_text("raise AssertionError('must never execute')")
        experiment = dict(
            program=code.name,
            result=result.name,
            sha256=hashlib.sha256(code.read_bytes()).hexdigest(),
        )
        run = dict(
            record=result.name,
            journal=db.name,
            run_id="one",
            experiments={"first": experiment, "repeat": experiment},
        )
        finding = dict(kind="observation", text="Tied here", evidence="scores", run="B")
        self.project.investigate(
            "a",
            "Repeat?",
            work=self.work,
            runs={"B": run},
            artifacts={"scores": result.name},
            findings={"tie": finding},
        )
        before = db.read_bytes()
        index = catalog(self.root, check=True)
        self.assertEqual(index["weather"]["investigations"]["a"]["experiments"], 2)
        self.assertEqual(before, db.read_bytes())
        code.write_text("pass")
        with self.assertRaisesRegex(ValueError, "trial.py"):
            catalog(self.root, check=True)

    def test_problem_is_optional_and_reusable_across_investigations(self):
        question = dict(
            objective="Forecast changes", constraints="Past only", acceptance="Lower MAE"
        )
        self.project.investigate("legacy", "Historical comparison")
        self.assertEqual(self.project.describe()["problems"], {})
        self.project.problem("goal", **question)
        problem = dict(question, metric="MAE", baseline="persistence")
        self.project.problem("forecast", **problem)
        with self.assertRaises(FileExistsError):
            self.project.problem("forecast", **question)
        for name in ("river", "lake"):
            self.project.investigate(name, "What changes?", problem="forecast")
        data = self.project.describe(check=True)
        self.assertEqual(data["problems"], {"goal": question, "forecast": problem})
        self.assertNotIn("problem", data["investigations"]["legacy"])
        for name in ("river", "lake"):
            self.assertEqual(data["investigations"][name]["problem"], "forecast")

    def test_invalid_problem_data_and_missing_links_are_rejected(self):
        goal = dict(objective="Forecast", constraints="Past only", acceptance="Lower MAE")
        for invalid in [dict(metric="MAE"), dict(baseline="repeat"), dict(acceptance="")]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                self.project.problem("bad", **(goal | invalid))
        with self.assertRaises(ValueError):
            self.project.problem("../parent", **goal)
        with self.assertRaisesRegex(ValueError, "Unknown problem"):
            self.project.investigate("a", "Ready?", problem="missing")
        folder = self.project.investigate("a", "Ready?")
        manifest = folder / "investigation.json"
        row = json.loads(manifest.read_text())
        manifest.write_text(json.dumps(dict(row, problem="missing")))
        with self.assertRaisesRegex(ValueError, "Unknown problem"):
            catalog(self.root)

    def test_bad_links_and_unknown_evidence(self):
        (self.work / "record").touch()
        Journal(self.work / "a.db").record("a", "research", "init", {})
        (self.work / "outside").symlink_to(self.base / "project.json")
        for kwargs in (
            dict(datasets=["other"]),
            dict(artifacts={"a": "../projects/weather/project.json"}),
            dict(artifacts={"a": "outside"}),
            dict(artifacts={"a": "missing"}),
            dict(runs={"b": dict(record="record", journal="a.db", run_id="wrong")}),
            dict(runs={"b": dict(record="record", journal="missing.db", run_id="a")}),
            dict(findings={"a": dict(kind="result", text="Missing link", evidence="unknown")}),
            dict(
                artifacts={"x": "record"},
                findings={"a": dict(kind="result", text="Wrong run", evidence="x", run="none")},
            ),
        ):
            with self.subTest(kwargs=kwargs), self.assertRaises((ValueError, OSError)):
                self.project.investigate("a", "Why?", work=self.work, **kwargs)
        self.assertFalse((self.work / "missing.db").exists())
        self.assertFalse(self.project.describe()["investigations"])

    def test_reject_unsafe_names_and_collisions(self):
        for name in ("..", "../outside", "/tmp/bad", "", "a/b"):
            with self.assertRaises(ValueError):
                Project(self.root, name).create("Unsafe")
        with self.assertRaises(FileExistsError):
            self.project.create("Changed")
        with self.assertRaises(FileExistsError):
            self.project.dataset("spring", self.inputs, "Changed")
        self.project.investigate("new", "Why?")
        with self.assertRaises(FileExistsError):
            self.project.investigate("new", "Replaced?")
        self.assertEqual(self.project.describe()["investigations"]["new"]["question"], "Why?")

    def test_hand_edits_checked_without_loading_external_files(self):
        folder = self.project.investigate("one", "A?")
        manifest = folder / "investigation.json"
        row = json.loads(manifest.read_text())
        row["runs"] = []
        manifest.write_text(json.dumps(row))
        with self.assertRaisesRegex(ValueError, "runs"):
            catalog(self.root, check=True)

    def test_check_closed_and_live_wal_journals(self):
        file = self.work / "study.db"
        journal = Journal(file)
        with sqlite3.connect(file) as db:
            db.execute("PRAGMA journal_mode=WAL")
        db.close()
        journal.record("closed", "test", "check", {})
        before = set(self.work.iterdir())
        self.project.investigate(
            "closed",
            "Completed?",
            work=self.work,
            runs={"B": dict(record=file.name, journal=file.name, run_id="closed")},
        )
        self.assertEqual(set(self.work.iterdir()), before)
        db = sqlite3.connect(file)
        self.addCleanup(db.close)
        db.execute("SELECT COUNT(*) FROM evidence")
        journal.record("live", "test", "check", {})
        self.project.investigate(
            "live",
            "Pending?",
            work=self.work,
            runs={"B": dict(record=file.name, journal=file.name, run_id="live")},
        )
        catalog(self.root, check=True)

    def test_edited_snapshot_cannot_be_used_by_new_work(self):
        self.inputs.write_text("[2]")
        with self.assertRaisesRegex(ValueError, "spring"):
            self.project.investigate("bad", "Inputs changed?", ["spring"])
        self.assertTrue(self.project.investigate("other", "Separate?").is_dir())

    def test_missing_catalog_is_empty_only_when_browsing(self):
        missing = self.root / "unknown"
        self.assertEqual(catalog(missing), {})
        with self.assertRaisesRegex(ValueError, "unknown"):
            catalog(missing, check=True)

    def test_duplicate_run_ids_cannot_hide_evidence(self):
        folder = self.project.investigate("paired", "Who won?")
        (folder / "work" / "later").touch()
        manifest = folder / "investigation.json"
        manifest.write_text(
            manifest.read_text().replace(
                '"runs": {}', '"runs": {"A":{"record":"missing"}, "A":{"record":"later"}}'
            )
        )
        with self.assertRaisesRegex(ValueError, "Duplicate.*A"):
            catalog(self.root, check=True)

"""Local lessons are optional hints whose cited evidence must still be available."""

import os
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from leanresearch import memory, research
from leanresearch.projects import Project


class MemoryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        home = patch.dict(os.environ, LEANRESEARCH_HOME=tmp.name)
        home.start()
        self.addCleanup(home.stop)
        self.study = research.open("power", "load", question="Predict demand", run_id="trial")
        self.study.experiment("daily", run=str, key="base")
        self.study.experiment(2, run=int, key="fit", sources=["base"])
        self.note = dict(
            trigger="Sparse seasonal series with phase drift",
            lesson="Check paired errors on contiguous blocks.",
            kind="win",
            exceptions="Blocks shorter than a cycle",
        )

    def test_curated_lessons_follow_the_project_and_keep_opposing_results(self):
        before = self.study.entries()
        win = memory.remember(self.study, "fit", **self.note)
        self.assertEqual(self.study.entries(), before)
        self.assertEqual(memory.remember(self.study, "fit", **self.note), win)
        self.assertEqual(win["exceptions"], self.note["exceptions"])
        self.assertEqual(win["source"]["project"], "power")
        self.assertEqual(win["source"]["investigation"], "load")
        self.assertEqual(win["source"]["run_id"], "trial")
        self.assertEqual(win["source"]["entry_id"], "fit")
        other = research.open("power", "supply", question="Predict generation")
        other.experiment(5, run=int, key="fit")
        mistake = memory.remember(
            other, "fit", kind="mistake", trigger="Phase drift", lesson="Short blocks misled."
        )
        self.assertEqual(memory.recall("power", "seasonal phase DRIFT"), [win, mistake])
        self.assertEqual(memory.recall("power", "seasonal phase drift", limit=1), [win])
        self.assertEqual(memory.recall("power", "paired errors"), [win])
        self.assertEqual(memory.recall("power", "power load fit"), [])
        self.assertEqual(memory.recall("lake", "phase drift"), [])
        self.assertEqual(
            memory.recall("lake", "phase drift", include_projects=("power",)), [win, mistake]
        )
        self.assertFalse((self.root / "projects/lake").exists())
        self.assertEqual(memory.recall("power", "phase drift", root=self.root / "elsewhere"), [])

    def test_unknown_failed_and_interrupted_sources_are_rejected(self):
        with self.assertRaises(ValueError):
            self.study.experiment("fail", run=int, key="bad")

        def stop(_):
            raise SystemExit

        with self.assertRaises(SystemExit):
            self.study.experiment(0, run=stop, key="interrupted")
        for key in ("missing", "bad", "interrupted"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                memory.remember(self.study, key, **self.note)
        self.assertEqual(memory.recall("power", "drift"), [])

    def test_only_the_cited_evidence_and_its_sources_are_pinned(self):
        base = memory.remember(self.study, "base", **self.note)
        fit = memory.remember(self.study, "fit", **self.note)
        self.study.experiment(1, run=int, key="later", sources=["fit"])
        self.assertEqual(memory.recall("power", "phase"), [base, fit])
        journal = self.study.path / "study.sqlite"
        with sqlite3.connect(journal) as db:
            db.execute(
                "UPDATE evidence SET data=replace(data, 'daily', 'hourly') WHERE label='base'"
            )
        db.close()
        self.assertEqual(memory.recall("power", "phase"), [])
        memory.remember(self.study, "fit", **self.note)
        journal.rename(journal.with_suffix(".missing"))
        self.assertEqual(memory.recall("power", "phase"), [])
        self.assertFalse(journal.exists())

    def test_dataset_change_hides_a_lesson_without_hiding_other_matches(self):
        source = self.root / "series"
        source.write_text("0")
        Project(self.root / "projects", "power").dataset("wind", source, "meter")
        second = research.open("power", "wind", question="Predict wind", datasets=["wind"])
        second.experiment(1, run=int, key="fit")
        memory.remember(second, "fit", **self.note)
        valid = memory.remember(self.study, "fit", **self.note)
        source.write_text("1")
        self.assertEqual(memory.recall("power", "phase", limit=1), [valid])

    def test_journal_key_must_still_identify_the_operation(self):
        memory.remember(self.study, "fit", **self.note)
        with sqlite3.connect(self.study.path / "study.sqlite") as db:
            db.execute("UPDATE evidence SET label='other' WHERE label='fit'")
        db.close()
        self.assertEqual(memory.recall("power", "phase"), [])

    def test_memory_files_cannot_redirect_between_projects(self):
        memory.remember(self.study, "fit", **self.note)
        other = research.open("lake", "wind", question="Predict wind speed")
        other.experiment(1, run=int, key="fit")
        projects = self.root / "projects"
        (projects / "lake/memory.json").symlink_to(projects / "power/memory.json")
        with self.assertRaises(ValueError):
            memory.recall("lake", "phase")
        with self.assertRaises(ValueError):
            memory.remember(other, "fit", **self.note)

    def test_scope_and_curation_are_explicit(self):
        for changes in (dict(trigger=" "), dict(kind="maybe"), dict(lesson=""), dict(exceptions=1)):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                memory.remember(self.study, "fit", **(self.note | changes))
        for invalid in (
            dict(include_projects="power"),
            dict(include_projects=[".."]),
            dict(limit=0),
        ):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                memory.recall("lake", "phase", **invalid)

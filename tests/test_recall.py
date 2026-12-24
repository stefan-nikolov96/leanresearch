"""Recall uses only local, registered, inspectable evidence."""

from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest

import z3

from leanresearch import memory, research
from leanresearch.journal import Journal
from leanresearch.projects import Project
from tests.test_capability_cli import invoke


class RecallTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.project = Project(self.root / "projects", "bikes")
        self.study = research.open("bikes", "cost", question="Allocate", root=self.root)

    def recall(self, query, **options):
        return memory.recall("bikes", query, root=self.root, **options)

    def finding(self, name, text, *, datasets=(), kind="result", journal=False):
        work = self.root / name
        work.mkdir()
        (work / "score").write_text("private appendix")
        ref = {"record": "score"}
        if journal:
            Journal(work / "saved.db").record("trial", "experiment", "first", {})
            ref.update(journal="saved.db", run_id="trial")
        self.project.investigate(
            name,
            "Where to allocate?",
            datasets=datasets,
            work=work,
            runs={"base": ref},
            artifacts={"table": "score"},
            findings={"total": dict(kind=kind, text=text, evidence="table", run="base")},
        )
        return work / "score"

    def test_registered_finding_includes_provenance_without_indexing_the_artifact(self):
        file = self.finding("winter", "Seasonal demand at capacity", kind="hypothesis")
        result = invoke(self.root, "recall", "other", "seasonal", "--include-project", "bikes")
        self.assertEqual(len(result), 1)
        row = result[0]
        self.assertEqual(row["kind"], "finding")
        self.assertEqual(row["finding_kind"], "hypothesis")
        self.assertEqual(row["text"], "Seasonal demand at capacity")
        self.assertEqual(
            row["source"],
            dict(
                project="bikes",
                investigation="winter",
                finding_id="total",
                run_id="base",
                artifact="table",
                path="score",
            ),
        )
        self.assertEqual(self.recall("private appendix"), [])
        self.assertEqual(invoke(self.root, "recall", "other", "seasonal"), [])
        file.unlink()
        self.assertEqual(self.recall("seasonal"), [])

    def test_a_finding_with_an_explicit_journal_requires_the_cited_run(self):
        work = self.finding("winter", "seasonal costs", journal=True).parent
        self.assertEqual(len(self.recall("seasonal")), 1)
        with sqlite3.connect(work / "saved.db") as db:
            db.execute("UPDATE evidence SET run='different'")
        db.close()
        self.assertEqual(self.recall("seasonal"), [])
        (work / "saved.db").unlink()
        self.assertEqual(self.recall("seasonal"), [])
        self.assertFalse((work / "saved.db").exists())

    def test_refutation_hypothesis_and_measurement_are_distinct(self):
        idea = self.study.hypothesis("Stockout risk", prediction="Enough capacity", key="idea")
        self.study.experiment(
            {"method": "ranked"}, run=lambda x: {"cost": 45}, sources=[idea["id"]], key="fit"
        )
        x = z3.Int("supply")
        self.study.verify([x == 0], x > 0, sources=["idea"], key="empty")
        before = self.study.entries()
        (hit,) = self.recall("counterexample")
        self.assertEqual(hit["kind"], "verification")
        self.assertEqual(hit["result"]["status"], "refuted")
        self.assertEqual(hit["result"]["witness"], {"supply": "0"})
        self.assertEqual(hit["source"]["entry_id"], "empty")
        self.assertEqual(hit["sources"], ["idea"])
        self.assertIn("supply", hit["formulas"])
        (hypothesis,) = self.recall("stockout", source="hypothesis")
        self.assertEqual(hypothesis["prediction"], "Enough capacity")
        (trial,) = self.recall("ranked cost", source="experiment")
        self.assertEqual(trial["result"]["cost"], 45)
        self.assertEqual(trial["candidate"], {"method": "ranked"})
        self.assertEqual(trial["source"]["run_id"], "main")
        self.assertEqual(self.recall("counterexample", source="lesson"), [])
        self.assertEqual(before, self.study.entries())

    def test_rank_rare_terms_more_highly_and_refresh_without_reindexing(self):
        self.finding("first", "electric demand")
        self.finding("second", "electric demand grows each morning")
        self.finding("third", "electric demand and unusual bottlenecks")
        self.assertEqual(
            self.recall("ELECTRIC bottlenecks", limit=1)[0]["source"]["investigation"], "third"
        )
        self.study.experiment({"investigate": "bottlenecks"}, run=lambda x: 5)
        self.assertEqual(len(self.recall("bottlenecks", include_projects=["bikes"])), 2)
        self.assertEqual(self.recall("!? "), [])
        self.assertEqual(
            self.recall("bottlenecks", source="finding"),
            invoke(self.root, "recall", "bikes", "bottlenecks", "--source", "finding"),
        )
        with self.assertRaises(ValueError):
            self.recall("electric", source="not-a-type")

    def test_failed_calls_reviews_stale_and_unlinked_evidence_stay_out(self):
        with self.assertRaises(ValueError):
            self.study.experiment("untrusted", run=int)
        self.study.experiment("untrusted", run=str, key="valid")
        self.study.challenge("valid", reviewer=lambda _: {"note": "sealed verdict"})
        self.assertEqual(self.recall("sealed verdict"), [])
        path = self.study.path / "study.sqlite"
        self.assertEqual(len(self.recall("untrusted")), 1)
        with sqlite3.connect(path) as db:
            db.execute("UPDATE evidence SET label='wrong' WHERE label='valid'")
        db.close()
        self.assertEqual(self.recall("untrusted"), [])
        path.rename(self.root / "moved")
        self.assertEqual(self.recall("untrusted"), [])
        self.assertFalse(path.exists())

    def test_skip_missing_redirected_or_stale_finding_before_limit(self):
        self.finding("valid", "Seasonal dispatch costs in winter")
        file = self.finding("link", "Seasonal")
        file.unlink()
        file.symlink_to(self.root / "valid/score")
        data = self.root / "data"
        data.write_text("aaa")
        self.project.dataset("meter", data, "sensors")
        self.finding("changed", "Seasonal", datasets=["meter"])
        data.write_text("bbb")
        restored = self.recall("seasonal", limit=1)
        self.assertEqual(restored[0]["source"]["investigation"], "valid")
        self.assertEqual(len(self.recall("seasonal")), 1)

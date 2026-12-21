"""Branch at a saved decision without replaying the path to it."""

from importlib.util import find_spec
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.discovery import Search, VERSION
from leanresearch.journal import Journal
from leanresearch.reviewed import Study
from tests.reviewed_cases import OBJECTIVE, approve, audit, measure, policy, two_proposals
from tests.search_cases import QUESTION


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class CheckpointTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "research.db"
        self.trial = Mock(return_value={"error": 2})
        self.confirm = Mock(return_value={"accept": True, "secret": "sealed-value"})
        self.lookup = Mock(
            return_value=Search(QUESTION["query"], VERSION, 5, "2026-01-01T00:00:00Z", ())
        )
        self.tools = dict(experiment=self.trial, measure=measure, search=self.lookup)

    def study(self, run_id="parent", **options):
        settings = dict(
            objective=OBJECTIVE,
            policy=policy,
            screen=approve,
            audit=audit,
            audit_rate=0,
            tools=self.tools,
            search_online=False,
        )
        return Study(self.db, run_id, **{**settings, **options})

    def test_change_priority_from_a_completed_study_without_replaying_or_leaking(self):
        def choose(phase, view):
            if phase == "discover":
                if not view["searches"]:
                    return dict(search=QUESTION)
                return two_proposals(phase, view)
            if phase == "prioritize" and view["completed"]:
                return dict(
                    next="finish", nomination=next(iter(view["completed"])), reason="One trial"
                )
            return policy(phase, view)

        parent = self.study(policy=choose, confirm=self.confirm)
        original = parent.start()
        self.assertEqual(original["status"], "recommended")
        solution = original["solution"]
        self.assertNotIn("sealed-value", json.dumps(solution))
        self.assertIsNone(solution["verification"])
        self.assertEqual(solution["representation"]["empirical"], "Needs data")
        self.assertEqual(solution["validation"]["prediction"], "unresolved")
        history = parent.history()
        rows = Journal(self.db).entries("parent")
        point = next(p for p in history if p["next"] == "prioritize")
        self.assertEqual(point["callbacks"], 4)
        self.assertTrue(point["forkable"])
        before = parent.inspect(point["id"])
        self.assertNotIn("solution", before)
        self.assertEqual([p["id"] for p in before["queue"]], ["reverse", "other"])
        self.assertFalse(before["completed"])
        self.assertNotIn("experiment", before["timing"])
        self.assertNotIn("sealed-value", json.dumps(before))
        self.assertIsNone(before["confirmation"])
        self.assertEqual(before["audit_summary"]["calls"], 0)

        def alternate(phase, view):
            if phase == "prioritize" and not view["completed"]:
                return dict(next="other", reason="Try the alternative first")
            return choose(phase, view)

        branch = parent.fork(point["id"], "alternative", policy=alternate)
        self.assertEqual(branch.history()[0]["next"], "prioritize")
        self.trial.assert_called_once()
        child = self.study("alternative", policy=alternate)
        result = child.resume()
        self.assertEqual(result["status"], "unconfirmed")
        self.assertIsNone(result["solution"])
        self.assertEqual(result["nomination"], "other")
        self.assertEqual(result["audit_summary"]["calls"], 1)
        self.assertIn("search", result["timing"])
        self.assertNotIn("search", result["branch_timing"])
        self.assertEqual(result["branch_timing"]["experiment"]["attempts"], 1)
        self.assertEqual(child.resume(), result)
        self.assertNotIn("sealed-value", json.dumps(result))
        copied = Journal(self.db).entries("alternative")
        self.assertEqual(copied[0]["data"]["origin"]["run_id"], "parent")
        self.assertEqual(copied[0]["data"]["origin"]["checkpoint_id"], point["id"])
        self.assertEqual([e["data"] for e in copied[1:5]], [e["data"] for e in rows[1:5]])
        self.assertEqual(copied[5]["data"]["result"]["next"], "other")
        self.assertNotIn("confirmation", [e["kind"] for e in copied])
        self.assertEqual(parent.resume(), original)
        self.assertEqual(parent.history(), history)
        self.assertEqual(Journal(self.db).entries("parent"), rows)
        self.assertEqual(self.trial.call_count, 2)
        self.lookup.assert_called_once()
        self.confirm.assert_called_once()
        with self.assertRaises(ValueError):
            self.study("alternative", confirm=self.confirm).resume()

    def test_external_requests_have_new_ids_and_corrections_cannot_be_forked(self):
        parent = self.study(policy=None)
        pending = parent.start()["pending"]
        pending = parent.submit(pending["id"], policy("reconnaissance", pending["view"]))["pending"]
        pending = parent.submit(pending["id"], two_proposals("discover", pending["view"]))[
            "pending"
        ]
        point = parent.history()[-1]
        child = parent.fork(point["id"], "child")
        alternative = child.resume()["pending"]
        self.assertEqual(alternative["view"], pending["view"])
        self.assertNotEqual(alternative["id"], pending["id"])
        with self.assertRaises(ValueError):
            child.submit(pending["id"], {})
        child.submit(alternative["id"], {})
        correction = child.history()[-1]
        self.assertFalse(correction["forkable"])
        with self.assertRaises(ValueError):
            child.fork(correction["id"], "escape")
        self.assertEqual(parent.pending(), pending)
        self.assertEqual(child.pending()["previous"], {})

    def test_reject_foreign_incompatible_and_frozen_points_and_existing_targets(self):
        parent = self.study()
        parent.start()
        history = parent.history()
        point = next(p for p in history if p["next"] == "prioritize")
        self.assertFalse(history[-1]["forkable"])
        child = parent.fork(point["id"], "taken")
        saved = child.history()
        for bad in ("", "missing", saved[0]["id"], None):
            with self.assertRaises(ValueError):
                parent.inspect(bad)
        with self.assertRaises(ValueError):
            self.study(audit_rate=1).history()
        with self.assertRaises(ValueError):
            parent.fork(point["id"], "taken")
        with self.assertRaises(ValueError):
            parent.fork(history[-1]["id"], "invalid")
        self.assertEqual(child.history(), saved)
        self.assertFalse(Journal(self.db).entries("invalid"))

    def test_failed_seed_rolls_back_both_checkpoint_and_evidence(self):
        from langgraph.checkpoint.sqlite import SqliteSaver

        parent = self.study()
        parent.start()
        point = next(p for p in parent.history() if p["next"] == "prioritize")
        put = SqliteSaver.put

        def fail(saver, *args, **kwargs):
            put(saver, *args, **kwargs)
            raise RuntimeError("interrupted")

        with patch.object(SqliteSaver, "put", fail), self.assertRaisesRegex(
            RuntimeError, "interrupted"
        ):
            parent.fork(point["id"], "retry")
        self.assertEqual(Journal(self.db).entries("retry"), [])
        branch = parent.fork(point["id"], "retry")
        self.assertEqual(branch.resume()["nomination"], "reverse")

    def test_fork_after_measurement_reuses_the_trial_and_requires_a_new_audit(self):
        parent = self.study(confirm=self.confirm)
        parent.start()
        point = next(
            p for p in parent.history() if p["next"] == "prioritize" and p["callbacks"] > 2
        )
        child = parent.fork(point["id"], "later", policy=None)
        packet = child.resume()["pending"]
        self.assertEqual(packet["view"], parent.inspect(point["id"])["view"])
        final = child.submit(packet["id"], policy("prioritize", packet["view"]))
        self.assertEqual(final["nomination"], "reverse")
        self.assertEqual(final["status"], "unconfirmed")
        self.assertEqual(set(final["branch_timing"]), {"prioritize", "audit"})
        self.assertEqual(final["audit_summary"]["calls"], 1)
        self.trial.assert_called_once()
        self.confirm.assert_called_once()

    def test_nested_forks_preserve_root_audit_sampling(self):
        # At step 5 the parent samples a review. Both child IDs alone would skip it.
        root = self.study(audit_rate=0.25)
        original = root.start()
        point = next(p for p in root.history() if p["next"] == "prioritize")
        branch = root.fork(point["id"], "sibling")
        child = branch.fork(branch.history()[0]["id"], "grandchild")
        result = child.resume()
        self.assertEqual(result["spec"]["origin"]["root_run_id"], "parent")
        self.assertEqual(result["spec"]["origin"]["run_id"], "sibling")
        self.assertIn("sample", original["audit_summary"]["by_trigger"])
        self.assertEqual(
            result["audit_summary"]["by_trigger"], original["audit_summary"]["by_trigger"]
        )
        self.assertEqual(len(branch.history()), 1)

    def test_inspection_does_not_initialize_a_journal_only_database(self):
        Journal(self.db).record("other", "discovery", "question", {})
        original = self.db.read_bytes()
        with self.assertRaises(ValueError):
            self.study().history()
        self.assertEqual(self.db.read_bytes(), original)

    def test_reject_incomplete_evidence_before_branching(self):
        parent = self.study()
        parent.start()
        point = next(p for p in parent.history() if p["next"] == "prioritize")
        with closing(sqlite3.connect(self.db)) as db, db:
            db.execute("DELETE FROM evidence WHERE run='parent' AND kind='discover'")
        with self.assertRaisesRegex(ValueError, "evidence"):
            parent.fork(point["id"], "missing")
        self.assertFalse(Journal(self.db).entries("missing"))

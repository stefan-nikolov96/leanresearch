"""Research policies can look for a mathematical lead before proposing a test."""

from importlib.util import find_spec
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.discovery import Search, VERSION
from leanresearch.journal import Journal
from leanresearch.reviewed import run_reviewed
from tests.reviewed_cases import IDEA, OBJECTIVE, approve, audit, measure, policy
from tests.test_discovery import HIT, response


QUESTION = dict(
    observation="trace",
    decision="Should the test bound signed or absolute error after rescaling?",
    query="Absolute value of a product of two real numbers",
)
CITATION = dict(
    step=3,
    rank=1,
    assumptions="The scale and the error are real.",
    impact="changed",
    reason="Bound the magnitude after rescaling and include a negative scale as a control.",
)


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class SearchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.tools = {"experiment": Mock(return_value={"error": 2}), "measure": measure}
        client = patch("leanresearch.discovery.urlopen")
        self.get = client.start()
        self.addCleanup(client.stop)
        default = patch.dict(os.environ, LEANRESEARCH_OFFLINE="0")
        default.start()
        self.addCleanup(default.stop)

    def study(self, *answers, run_id="trial", **options):
        prompts = iter(answers)
        self.views = []

        def decide(phase, view):
            if phase == "discover":
                self.views.append(view)
                return next(prompts)
            return policy(phase, view)

        result = run_reviewed(
            self.db,
            run_id,
            objective=OBJECTIVE,
            policy=decide,
            screen=approve,
            audit=audit,
            audit_rate=0,
            tools=self.tools,
            **options,
        )
        self.entries = Journal(self.db).entries(run_id)
        return result

    def test_refine_after_empty_result_and_link_actual_hit(self):
        self.get.side_effect = [response(), response(HIT)]
        result = self.study(
            {"search": dict(QUESTION, query="Rescaling")},
            {"search": QUESTION},
            {"proposals": [dict(IDEA, citation=dict(CITATION, step=5))]},
        )
        self.assertEqual(result["nomination"], "reverse")
        self.assertEqual([len(v["searches"]) for v in self.views], [0, 1, 2])
        self.assertIn("Lean Finder", self.views[0]["lean_finder"])
        self.assertTrue(all("interpretations" not in v for v in self.views))
        sent = json.loads(self.get.call_args.args[0].data)
        self.assertEqual(sent, dict(inputs=QUESTION["query"], version=VERSION, top_k=5))
        attempt = self.views[2]["searches"][-1]
        self.assertEqual(self.entries[5]["kind"], "search")
        self.assertEqual(attempt["inputs"], QUESTION)
        self.assertEqual(attempt["result"]["hits"][0]["formal_name"], HIT["formal_name"])
        self.assertEqual(result["leads"][0]["source_query"], QUESTION["query"])
        self.assertEqual(result["leads"][0]["hit"], attempt["result"]["hits"][0])
        self.assertEqual(result["leads"][0]["proposal"], "reverse")
        self.assertEqual(result["leads"][0]["impact"], "changed")
        self.assertEqual(result["dossiers"]["reverse"]["proposal"]["citation"]["step"], 5)
        self.assertEqual([v["callbacks"] for v in self.views], [1, 3, 5])
        self.assertEqual(result["callbacks"], len(self.entries) - 2)

    def test_offline_miss_and_service_failure_preserve_empirical_route(self):
        self.get.side_effect = OSError("down")
        for online, error in [(False, "CacheMiss"), (True, "down")]:
            result = self.study(
                {"search": QUESTION},
                {"proposals": [IDEA]},
                run_id=str(online),
                search_online=online,
            )
            self.assertEqual(result["nomination"], "reverse")
            self.assertIn(error, self.views[1]["searches"][0]["error"])
            self.assertEqual(result["leads"], [])
        self.get.assert_called_once()

    def test_environment_disables_default_service_but_allows_registered_replay(self):
        with patch.dict(os.environ, LEANRESEARCH_OFFLINE="1"):
            self.study({"search": QUESTION}, {"proposals": []}, run_id="offline")
            self.assertIn("offline", self.views[0]["lean_finder"])
            self.assertIn("CacheMiss", self.views[1]["searches"][0]["error"])
            self.tools["search"] = Mock(
                return_value=Search("Wrong query", VERSION, 5, "2026-01-01T00:00:00+00:00", ())
            )
            self.study({"search": QUESTION}, {"proposals": []}, run_id="custom")
            self.assertIn("different query", self.views[1]["searches"][0]["error"])
        self.get.assert_not_called()

    def test_retry_preserves_citations_and_does_not_repeat_the_experiment(self):
        self.get.side_effect = [TimeoutError("timeout"), response(HIT)]
        self.tools["experiment"].side_effect = TimeoutError("costly")
        result = self.study(
            {"search": QUESTION},
            {"proposals": [dict(IDEA, citation=CITATION)]},
            search_attempts=2,
        )
        self.assertEqual(self.get.call_count, 2)
        self.tools["experiment"].assert_called_once()
        self.assertIn("costly", result["deferred"]["reverse"])
        self.assertEqual(result["leads"][0]["source_query"], QUESTION["query"])
        self.assertEqual([e["kind"] for e in self.entries].count("search"), 1)
        row = self.entries[3]["data"]
        self.assertIsNone(row["error"])
        self.assertIn("timeout", row["retries"][0]["error"])
        self.assertEqual(result["timing"]["search"]["attempts"], 2)
        self.assertGreater(result["timing"]["search"]["waiting_ms"], 0)
        self.assertEqual(
            self.views[1]["searches"],
            [{k: v for k, v in row.items() if k not in ("timing", "retries")}],
        )

    def test_search_retry_exhaustion_and_permanent_failures_return_to_discovery(self):
        lookup = self.tools["search"] = Mock()
        for run, error, options, count in [
            ("default", TimeoutError("timeout"), {}, 1),
            ("limited", ConnectionError("broken"), {"search_attempts": 2}, 2),
            ("permanent", ValueError("invalid"), {"search_attempts": 2}, 1),
        ]:
            lookup.reset_mock()
            lookup.side_effect = error
            result = self.study({"search": QUESTION}, {"proposals": [IDEA]}, run_id=run, **options)
            self.assertEqual(lookup.call_count, count)
            self.assertEqual(result["nomination"], "reverse")
            self.assertIn(str(error), self.views[1]["searches"][0]["error"])
            self.assertEqual(result["timing"]["search"]["attempts"], count)
        for invalid in [True, 0, -1, 1.5]:
            with self.assertRaisesRegex(ValueError, "search_attempts"):
                self.study(search_attempts=invalid)

    def test_invalid_queries_and_missing_hits_cannot_support_a_proposal(self):
        self.get.side_effect = lambda *a, **k: response(HIT)
        for i, request in enumerate(
            [
                {"search": dict(QUESTION, observation="other")},
                {"search": QUESTION, "proposals": [IDEA]},
                {"search": dict(QUESTION, decision="")},
            ]
        ):
            self.assertEqual(self.study(request, run_id=str(i))["status"], "failed")
        self.get.assert_not_called()
        for i, edit in enumerate([{"step": 2}, {"rank": 2}, {"rank": True}, {"reason": ""}]):
            result = self.study(
                {"search": QUESTION},
                {"proposals": [dict(IDEA, citation={**CITATION, **edit})]},
                run_id=f"bad-{i}",
            )
            self.assertEqual(result["status"], "failed")
            self.assertFalse(result["dossiers"])
        self.tools["experiment"].assert_not_called()

    def test_custom_source_crash_after_journal_commit_reuses_response(self):
        lookup = Mock(
            return_value=Search(QUESTION["query"], VERSION, 5, "2026-01-01T00:00:00+00:00", ())
        )
        self.tools["search"] = lookup
        save = Journal.record

        def interrupt(journal, run_id, kind, *args):
            save(journal, run_id, kind, *args)
            if kind == "search":
                raise RuntimeError("interrupted")

        with patch.object(Journal, "record", interrupt):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.study({"search": QUESTION})
        result = self.study({"proposals": [IDEA]}, resume=True)
        self.assertEqual(result["nomination"], "reverse")
        self.assertEqual(self.views[0]["searches"][0]["result"]["hits"], [])
        lookup.assert_called_once_with(QUESTION["query"])
        self.get.assert_not_called()

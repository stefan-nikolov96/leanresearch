"""Research policies can look for a mathematical lead before proposing a test."""

from importlib.util import find_spec
import json
import os
from pathlib import Path
import tempfile
from threading import Barrier, Event, Lock
import unittest
from unittest.mock import Mock, patch

from leanresearch.discovery import Search, VERSION
from leanresearch.journal import Journal
from leanresearch.reviewed import Study, run_reviewed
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

    def test_default_finder_overlaps_reads_but_keeps_citations_in_request_order(self):
        second = Event()
        other = dict(QUESTION, query="Triangle inequality")
        repeated = dict(
            QUESTION,
            decision="Does the same bound apply to a second test?",
            query="  " + QUESTION["query"],
        )

        def fetch(message, **kwargs):
            query = json.loads(message.data)["inputs"]
            if query == QUESTION["query"]:
                if not second.wait(5):
                    raise TimeoutError("The second lookup never started")
                return response(HIT)
            second.set()
            return response()

        self.get.side_effect = fetch
        result = self.study(
            {"search": [QUESTION, other, QUESTION, repeated]},
            {"proposals": [dict(IDEA, citation=dict(CITATION, step=5))]},
        )
        self.assertEqual(self.get.call_count, 2)
        self.assertEqual(result["nomination"], "reverse", result["reason"])
        self.assertEqual([v["callbacks"] for v in self.views], [1, 5])
        searches = self.views[1]["searches"]
        self.assertEqual([s["inputs"] for s in searches], [QUESTION, other, repeated])
        self.assertEqual([s["step"] for s in searches], [3, 4, 5])
        self.assertEqual([s["next"] for s in searches], ["search", "search", "discover"])
        self.assertEqual(searches[0]["result"], searches[2]["result"])
        self.assertEqual(searches[1]["result"]["hits"], [])
        self.assertEqual(result["leads"][0]["step"], 5)
        self.assertEqual(result["timing"]["search"]["attempts"], 2)
        self.assertEqual(self.entries[5]["data"]["shared_step"], 3)
        self.assertNotIn("shared_step", searches[2])

    def test_parallel_retries_belong_only_to_their_query(self):
        from collections import Counter

        calls = Counter()
        lock, pair = Lock(), Barrier(2, timeout=5)
        active = peak = 0

        def lookup(query):
            nonlocal active, peak
            with lock:
                active += 1
                peak = max(active, peak)
                calls[query] += 1
                attempt = calls[query]
            try:
                if attempt == 1 and query in ("first", "second"):
                    pair.wait()
                if (query == "first" and attempt == 1) or query == "second":
                    raise TimeoutError(query)
                if query == "third":
                    raise ValueError("invalid")
                return Search(query, VERSION, 5, "2026-01-01T00:00:00Z", ())
            finally:
                with lock:
                    active -= 1

        self.tools["search"] = lookup
        queries = ["first", "second", "third", "fourth"]
        result = self.study(
            {"search": [dict(QUESTION, query=q) for q in queries]},
            {"proposals": [IDEA]},
            search_concurrency=2,
            search_attempts=2,
        )
        self.assertEqual(peak, 2)
        self.assertEqual(calls, dict(first=2, second=2, third=1, fourth=1))
        rows = [r["data"] for r in self.entries if r["kind"] == "search"]
        self.assertEqual(
            [r["error"] for r in rows], [None, "TimeoutError: second", "ValueError: invalid", None]
        )
        self.assertEqual([len(r.get("retries", [])) for r in rows], [1, 1, 0, 0])
        for row in rows[:2]:
            self.assertIn(row["inputs"]["query"], row["retries"][0]["error"])
        self.assertEqual(result["timing"]["search"]["attempts"], 6)
        self.assertEqual(result["nomination"], "reverse")
        self.tools["experiment"].assert_called_once()

    def test_registered_source_stays_on_the_host_thread_by_default(self):
        import sqlite3

        # A local tool may rely on a thread-bound database connection.
        connection = sqlite3.connect(":memory:")
        self.addCleanup(connection.close)
        calls = []

        def lookup(query):
            connection.execute("SELECT 1")
            calls.append(query)
            if calls.count(query) == 1:
                raise TimeoutError(query)
            return Search(query, VERSION, 5, "2026-01-01T00:00:00Z", ())

        self.tools["search"] = lookup
        batch = [QUESTION, dict(QUESTION, query="second"), dict(QUESTION, decision="Another test")]
        result = self.study({"search": batch}, {"proposals": []}, search_attempts=2)
        self.assertEqual(calls, [QUESTION["query"], QUESTION["query"], "second", "second"])
        self.assertEqual(result["timing"]["search"]["attempts"], 4)
        self.assertEqual(self.entries[5]["data"]["shared_step"], 3)
        self.assertEqual(len(self.entries[4]["data"]["retries"]), 1)

    def test_direct_proposals_cannot_bypass_validation_with_pool_citations(self):
        result = self.study({"proposals": [dict(IDEA, citations=[CITATION])]})
        self.assertEqual(result["status"], "failed")
        self.assertIn("citation", result["reason"])
        self.assertFalse(result["dossiers"])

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

    def test_external_discovery_gets_one_packet_after_the_whole_offline_batch(self):
        def study(limit):
            return Study(
                self.db,
                "offline",
                objective=OBJECTIVE,
                tools=self.tools,
                search_concurrency=limit,
                search_attempts=2,
                search_online=False,
            )

        for invalid in [True, 0, -1, 1.5]:
            with self.assertRaisesRegex(ValueError, "search_concurrency"):
                study(invalid)
        host = study(2)
        first = host.start()["pending"]
        discover = host.submit(first["id"], policy(first["phase"], first["view"]))["pending"]
        queries = [QUESTION, dict(QUESTION, query="Triangle inequality")]
        packet = host.submit(discover["id"], {"search": queries})["pending"]
        with self.assertRaisesRegex(ValueError, "incompatible"):
            study(1).resume()
        self.assertEqual(study(2).pending(), packet)
        self.assertEqual(packet["phase"], "discover")
        self.assertEqual(packet["step"], 5)
        rows = packet["view"]["searches"]
        self.assertEqual([r["inputs"] for r in rows], queries)
        self.assertTrue(all("CacheMiss" in r["error"] and "retries" not in r for r in rows))
        self.get.assert_not_called()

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

    def test_batch_resume_preserves_query_positions_after_partial_journal_commit(self):
        queries = ["Absolute value of a product", "Triangle inequality"]
        batch = [dict(QUESTION, query=q) for q in queries]
        lookup = self.tools["search"] = Mock(
            side_effect=lambda q: Search(q, VERSION, 5, "2026-01-01T00:00:00+00:00", ())
        )
        save = Journal.record

        def interrupt(journal, run_id, kind, *args):
            save(journal, run_id, kind, *args)
            if kind == "search":
                raise RuntimeError("interrupted")

        with patch.object(Journal, "record", interrupt):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.study({"search": batch}, search_concurrency=2)
        self.assertCountEqual([c.args[0] for c in lookup.call_args_list], queries)
        self.assertEqual(Journal(self.db).entries("trial")[-1]["data"]["step"], 3)
        self.study({"proposals": []}, search_concurrency=2, resume=True)
        rows = [e["data"] for e in self.entries if e["kind"] == "search"]
        self.assertEqual([row["step"] for row in rows], [3, 4])
        self.assertEqual([row["result"]["query"] for row in rows], queries)
        self.assertEqual(lookup.call_count, 2)

    def test_batch_resume_reuses_completed_sibling_before_journal_commit(self):
        from langgraph.checkpoint.sqlite import SqliteSaver

        class Crash(BaseException):
            pass

        sibling = Event()
        calls = []
        persist = SqliteSaver.put_writes

        def notify_after_save(saver, config, writes, *args, **kwargs):
            persist(saver, config, writes, *args, **kwargs)
            if any(
                isinstance(v, dict) and v.get("query") == "Triangle inequality" for _, v in writes
            ):
                sibling.set()

        def lookup(query):
            calls.append(query)
            if query == QUESTION["query"] and calls.count(query) == 1:
                if not sibling.wait(5):
                    raise TimeoutError("The second lookup was never saved")
                raise Crash
            return Search(query, VERSION, 5, "2026-01-01T00:00:00+00:00", ())

        self.tools["search"] = lookup
        batch = [QUESTION, dict(QUESTION, query="Triangle inequality")]
        with patch.object(SqliteSaver, "put_writes", notify_after_save), self.assertRaises(Crash):
            self.study({"search": batch}, search_concurrency=2)
        self.assertNotIn("search", [e["kind"] for e in Journal(self.db).entries("trial")])
        self.study({"proposals": []}, search_concurrency=2, resume=True)
        self.assertCountEqual(calls, [QUESTION["query"], QUESTION["query"], "Triangle inequality"])
        self.assertEqual([row["inputs"] for row in self.views[0]["searches"]], batch)

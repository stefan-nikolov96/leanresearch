import io
import json
import os
from contextlib import redirect_stderr, redirect_stdout
from hashlib import sha256
from http.client import IncompleteRead
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from leanresearch import discovery
from leanresearch.__main__ import main
from leanresearch.discovery import CacheMiss, DiscoveryError, VERSION, match, read_search, search

HIT = {
    "formal_name": "abs_mul",
    "kind": "theorem",
    "type": "∀ x y, |x * y| = |x| * |y|",
    "url": "https://example.org/math/abs_mul",
}


def response(*hits):
    return io.BytesIO(json.dumps({"results": hits}).encode())


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        mock = patch("leanresearch.discovery.urlopen")
        self.get = mock.start()
        self.addCleanup(mock.stop)
        mode = patch.dict(os.environ, LEANRESEARCH_OFFLINE="0")
        mode.start()
        self.addCleanup(mode.stop)

    def test_search_fetches_a_new_question_by_default_and_replays_exactly(self):
        self.get.return_value = response(HIT)
        self.assertEqual(search("group", cache=self.root).hits[0].formal_name, "abs_mul")
        search("group", cache=self.root, online=False)
        self.get.assert_called_once()

    def test_explicit_offline_always_wins(self):
        with self.assertRaises(CacheMiss):
            search("group", cache=self.root, online=False)
        with self.assertRaises(ValueError):
            search("group", cache=self.root, refresh=True, online=False)
        with patch.dict(os.environ, LEANRESEARCH_OFFLINE="1"):
            with self.assertRaises(CacheMiss):
                search("group", cache=self.root, online=True)
            with self.assertRaises(ValueError):
                search("group", cache=self.root, refresh=True)
        self.get.assert_not_called()

    def test_cli_default_and_offline(self):
        command = ["leanresearch", "search", "public math", "--cache", str(self.root)]
        self.get.return_value = response(HIT)
        with patch("sys.argv", command), redirect_stdout(io.StringIO()) as out:
            main()
        self.assertEqual(json.loads(out.getvalue())["hits"][0]["formal_name"], "abs_mul")
        with patch("sys.argv", command + ["--offline"]), redirect_stdout(io.StringIO()):
            main()
        with patch("sys.argv", command + ["--offline", "--limit", "3"]):
            with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
                main()
            self.assertIn("not cached", err.getvalue())
        self.get.assert_called_once()

    def test_trial_records_empty_result_cache_hit_and_service_failure(self):
        self.get.side_effect = [response(), URLError("unavailable")]
        for _ in range(2):
            self.assertEqual(discovery.trial_search(" question ", root=self.root).hits, ())
        with self.assertRaises(DiscoveryError):
            discovery.trial_search("refinement", root=self.root)
        log = (self.root / "searches.jsonl").read_text().splitlines()
        first, again, failed = map(json.loads, log)
        self.assertEqual(
            [first["origin"], again["origin"], failed["origin"]], ["online", "cache", "error"]
        )
        self.assertEqual(first["query"], "question")
        snapshot = self.root / "library" / first["snapshot"]
        self.assertEqual(first["sha256"], sha256(snapshot.read_bytes()).hexdigest())
        self.assertEqual(first["sha256"], again["sha256"])
        self.assertEqual(failed["exit"], 1)
        self.assertIn("unavailable", failed["error"])
        self.assertNotIn("snapshot", failed)
        self.assertEqual(self.get.call_count, 2)

    def test_trial_batch_deduplicates_before_logging_and_keeps_partial_results(self):
        self.get.side_effect = [response(HIT), URLError("unavailable"), response()]
        rows = discovery.trial_search_many(
            [" first ", "failed", "first", "empty", "failed"], root=self.root
        )
        self.assertEqual([item["query"] for item in rows], ["first", "failed", "empty"])
        self.assertEqual(discovery.validate_search(rows[0]["result"]).hits[0].rank, 1)
        self.assertIsNone(rows[0]["error"])
        self.assertIsNone(rows[1]["result"])
        self.assertIn("unavailable", rows[1]["error"])
        self.assertEqual(rows[2]["result"]["hits"], [])
        replay = discovery.trial_search_many(["empty", "first"], root=self.root, online=False)
        self.assertEqual(replay, [rows[2], rows[0]])
        self.assertEqual(self.get.call_count, 3)
        log = (self.root / "searches.jsonl").read_text().splitlines()
        self.assertEqual(
            [json.loads(e)["origin"] for e in log], ["online", "error", "online", "cache", "cache"]
        )

    def test_truncated_response_cannot_abort_a_batch(self):
        broken = response()
        with patch.object(broken, "read", side_effect=IncompleteRead(b"partial")):
            self.get.side_effect = [broken, response(HIT)]
            failed, success = discovery.trial_search_many(["first", "second"], root=self.root)
        log = (self.root / "searches.jsonl").read_text().splitlines()
        self.assertIn("IncompleteRead", failed["error"])
        self.assertEqual(json.loads(log[0])["origin"], "error")
        self.assertEqual(json.loads(log[1])["exit"], 0)
        self.assertEqual(success["result"]["hits"][0]["formal_name"], "abs_mul")

    def test_trial_input_preserves_bracketed_math_and_rejects_bad_batches(self):
        question = "[0, 1] is compact in ℝ"
        self.get.return_value = response()
        item = discovery.trial_search_input(question, root=self.root)
        self.assertEqual(item["query"], question)
        for malformed in ('["do not send", 2]', '["truncated"', "[{}]", "[]"):
            with self.assertRaises(ValueError):
                discovery.trial_search_input(malformed, root=self.root)
        with self.assertRaises(ValueError):
            discovery.trial_search_many("never split into letters", root=self.root)
        self.get.assert_called_once()

    def test_trial_respects_forced_offline_mode(self):
        with patch.dict(os.environ, LEANRESEARCH_OFFLINE="1"):
            with self.assertRaises(CacheMiss):
                discovery.trial_search("missing", root=self.root)
        self.get.assert_not_called()
        self.assertEqual(json.loads((self.root / "searches.jsonl").read_text())["exit"], 1)

    def test_roundtrip_and_request(self):
        self.get.return_value = response(HIT)
        original = search("  absolute ∑  ", cache=self.root, online=True, timeout=11)
        request = self.get.call_args.args[0]
        self.assertEqual(
            json.loads(request.data), {"inputs": "absolute ∑", "version": VERSION, "top_k": 5}
        )
        self.assertEqual(self.get.call_args.kwargs["timeout"], 11)
        self.assertEqual(original.hits[0].rank, 1)
        self.assertEqual(original, search("absolute ∑", cache=self.root, online=True))
        self.get.assert_called_once()
        for kwargs in ({"version": "other"}, {"limit": 1}):
            with self.assertRaises(CacheMiss):
                search("absolute ∑", cache=self.root, online=False, **kwargs)

    def test_broken_refresh_preserves_cache(self):
        self.get.side_effect = [response(HIT), URLError("timeout")]
        original = search("a", cache=self.root, online=True)
        with self.assertRaises(DiscoveryError):
            search("a", cache=self.root, online=True, refresh=True)
        self.assertEqual(search("a", cache=self.root), original)

    def test_reject_bad_service_data_without_caching(self):
        for raw in (
            b"oops",
            b'{"error":"unavailable"}',
            b'{"results":[{}]}',
            b'{"results":"oops"}',
            b"x" * 2_000_001,
        ):
            self.get.return_value = io.BytesIO(raw)
            with self.assertRaises(DiscoveryError):
                search("abc", cache=self.root, online=True)
            self.assertFalse(list(self.root.iterdir()))

    def test_corrupted_cache_is_visible(self):
        self.get.return_value = response(HIT)
        search("sum", cache=self.root, online=True)
        path = next(self.root.iterdir())
        data = json.loads(path.read_text())
        data["hits"][0]["rank"] = 3
        path.write_text(json.dumps(data))
        with self.assertRaises(DiscoveryError):
            read_search(path)

    def test_local_matches_keep_provenance(self):
        extra = {**HIT, "formal_name": "other", "type": "identity"}
        self.get.side_effect = [response(extra, HIT), response(HIT)]
        for q in ["sum inequality", "products"]:
            search(q, cache=self.root, online=True)
        found = match("abs_mul products", cache=self.root)
        self.assertEqual(
            [(h.hit.formal_name, h.source_query, h.hit.rank) for h in found],
            [("abs_mul", "products", 1)],
        )
        self.assertEqual(match("irrelevant", cache=self.root), [])
        self.assertEqual(self.get.call_count, 2)

    def test_prevent_invalid_inputs(self):
        for limit in [True, 0, 21, 3.2]:
            with self.assertRaises(ValueError):
                search("x", cache=self.root, limit=limit)
        with self.assertRaises(ValueError):
            search(" ", cache=self.root)
        self.get.assert_not_called()

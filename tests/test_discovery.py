import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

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

    def test_exact_lookup_is_offline_unless_allowed(self):
        with self.assertRaises(CacheMiss):
            search("group", cache=self.root)
        with self.assertRaises(ValueError):
            search("group", cache=self.root, refresh=True)
        self.get.assert_not_called()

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
                search("absolute ∑", cache=self.root, **kwargs)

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

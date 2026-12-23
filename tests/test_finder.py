import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.error import URLError

from leanresearch import discovery, finder
from tests.test_discovery import HIT, response


class FinderTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        env = patch.dict(os.environ, LEANRESEARCH_HOME=temp.name, LEANRESEARCH_OFFLINE="0")
        env.start()
        self.addCleanup(env.stop)
        http = patch("leanresearch.discovery.urlopen")
        self.get = http.start()
        self.addCleanup(http.stop)

    def test_batch_keeps_every_rank_and_separates_misses_from_empty_answers(self):
        other = dict(HIT, formal_name="abs_add")
        mirror = dict(HIT, url="https://example.org/other")
        self.get.side_effect = [
            response(other, HIT),
            URLError("unavailable"),
            response(),
            response(mirror),
        ]
        results = finder.find(" first ", "failed", "empty", "first", "last")
        self.assertEqual(self.get.call_count, 4)
        self.assertEqual(results.compact()["queries"], ["first", "empty", "last"])
        self.assertEqual(list(results.errors), ["failed"])
        self.assertIn("unavailable", results.errors["failed"])
        self.assertEqual([h["formal_name"] for h in results.hits], ["abs_add", "abs_mul"])
        sources = results.hits[1]["sources"]
        self.assertEqual(
            [(s["query"], s["rank"], s["url"]) for s in sources],
            [("first", 2, HIT["url"]), ("last", 1, mirror["url"])],
        )
        self.assertEqual(sources[0]["version"], discovery.VERSION)
        self.assertEqual(sources[0]["limit"], 5)
        self.assertTrue(sources[0]["retrieved_at"])
        self.assertEqual([p.name for p in self.root.iterdir()], ["library"])
        self.assertEqual(finder.find("first", "last", online=False).hits, results.hits)
        self.assertEqual(self.get.call_count, 4)

    def test_expand_keeps_distinct_signatures_even_with_the_same_preview(self):
        prefix = "∀ x : ℝ, " + "x ≥ 0 → " * 50
        self.get.side_effect = [
            response(dict(HIT, type=prefix + "x ≥ 0")),
            response(dict(HIT, type=prefix + "x > 0")),
        ]
        results = finder.find("alpha", "beta")
        compact = results.compact()
        self.assertEqual(len(compact["hits"]), 2)
        self.assertNotIn(prefix, json.dumps(compact, ensure_ascii=False))
        expanded = results.expand("abs_mul")
        self.assertEqual(json.loads(json.dumps(expanded)), expanded)
        self.assertEqual(
            [h["type"] for h in expanded["hits"]], [prefix + "x ≥ 0", prefix + "x > 0"]
        )
        with self.assertRaisesRegex(ValueError, "missing"):
            results.expand("missing")

    def test_offline_history_ranks_saved_names_and_restores_all_their_sources(self):
        self.get.side_effect = [response(HIT), response(dict(HIT, type="a different type"))]
        finder.find("products")
        finder.find("second", limit=3)
        with patch.dict(os.environ, LEANRESEARCH_OFFLINE="1"):
            results = finder.history("products", limit=1)
            self.assertEqual({h["type"] for h in results.hits}, {HIT["type"], "a different type"})
            self.assertEqual(finder.history(limit=1).compact()["queries"], ["second"])
            self.assertEqual(finder.history("unrelated").hits, [])
            self.assertEqual(finder.history(root=self.root / "other").hits, [])
            self.assertIn("second", finder.find("second", online=True).errors)
            self.assertEqual(finder.find("second", limit=3).hits[0]["type"], "a different type")
        self.assertEqual(self.get.call_count, 2)

    def test_related_distinguishes_mentions_from_co_hits_and_proof_dependencies(self):
        target = dict(HIT, type="∀ {R : Type} [Field R] (x : R), Real.f x = Real.g x")
        self.get.side_effect = [
            response(target, dict(HIT, formal_name="Real.f")),
            response(dict(HIT, formal_name="Real"), dict(HIT, formal_name="Real.g")),
        ]
        results = finder.find("one", "two")
        links = results.related("abs_mul")
        self.assertEqual(links["type_references"], ["Field", "Real.f", "Real.g"])
        self.assertEqual(links["co_hits"], ["Real.f"])
        self.assertIsNone(links["proof_dependencies"])
        self.assertEqual(finder.history("abs_mul").related("abs_mul"), links)
        self.assertEqual(self.get.call_count, 2)

    def test_exact_name_precedes_higher_ranked_lexical_matches(self):
        self.get.return_value = response(dict(HIT, formal_name="abs_mul_le"), HIT)
        finder.find("products")
        results = finder.history("abs_mul", limit=1)
        self.assertEqual(len(results.hits), 1)
        (hit,) = results.expand("abs_mul")["hits"]
        self.assertEqual(hit["sources"][0]["rank"], 2)
        self.assertEqual(results.related("abs_mul")["co_hits"], ["abs_mul_le"])
        self.get.assert_called_once()

    def test_separate_library_cannot_read_redirected_snapshots(self):
        self.get.return_value = response(HIT)
        finder.find("products")
        private = self.root / "library"
        other = self.root / "trial"
        other.mkdir()
        (other / "library").symlink_to(private)
        with self.assertRaises(ValueError):
            finder.history(root=other)
        with self.assertRaises(ValueError):
            finder.find("products", root=other)
        (other / "library").unlink()
        (other / "library").mkdir()
        (snapshot,) = private.glob("*.json")
        (other / "library" / snapshot.name).symlink_to(snapshot)
        with self.assertRaises(discovery.DiscoveryError):
            finder.history("products", root=other)
        self.assertIn("products", finder.find("products", root=other).errors)
        self.get.assert_called_once()

    def test_reject_invalid_batch_before_sending_anything(self):
        for args in [(), ("good", None), (["bad"],)]:
            with self.assertRaises(ValueError):
                finder.find(*args)
        with self.assertRaises(ValueError):
            finder.find("private", online="false")
        self.get.assert_not_called()

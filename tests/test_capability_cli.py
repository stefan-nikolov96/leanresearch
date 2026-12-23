"""Offline smoke tests for the standalone research commands."""

from contextlib import redirect_stdout
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from leanresearch import memory, research
from leanresearch.__main__ import main


def invoke(root, *args, status=0):
    output = io.StringIO()
    with patch("sys.argv", ["leanresearch", "--root", str(root), *args]), redirect_stdout(output):
        try:
            main()
        except SystemExit as exc:
            if exc.code != status:
                raise
        else:
            if status:
                raise AssertionError(f"Expected exit {status}")
    return json.loads(output.getvalue())


class CapabilityCLI(unittest.TestCase):
    @patch.dict(os.environ, LEANRESEARCH_OFFLINE="1")
    def test_find_then_expand_from_a_different_invocation(self):
        root = Path(__file__).resolve().parents[1] / "benchmarks/gauge"
        query = "The absolute value of a product of two real numbers is the product of their absolute values."
        result = invoke(root, "find", query, "uncached question", query, status=1)
        self.assertIn("uncached question", result["errors"])
        self.assertEqual(result["queries"], [query])
        self.assertIn("abs_mul", [hit["formal_name"] for hit in result["hits"]])
        hit = invoke(root, "history", "abs_mul", "--expand")["hits"][0]
        self.assertTrue(hit["type"])
        self.assertIn(query, [s["query"] for s in hit["sources"]])
        self.assertIn("co_hits", invoke(root, "history", "abs_mul", "--related"))
        self.assertIn(query, invoke(root, "history", "--limit", "6")["queries"])

    def test_recall_respects_root_and_requested_projects(self):
        with TemporaryDirectory() as root:
            study = research.open("power", "dispatch", question="What binds?", root=root)
            trial = study.experiment({"limit": 1}, run=dict)
            memory.remember(study, trial["id"], kind="win", trigger="clipping", lesson="Test ties")
            self.assertEqual(invoke(root, "recall", "other", "clipping"), [])
            (record,) = invoke(root, "recall", "other", "clipping", "--include-project", "power")
            self.assertEqual(record["source"]["entry_id"], trial["id"])

from contextlib import redirect_stdout
import io
from itertools import product
import json
from pathlib import Path
import tempfile
import unittest

from benchmarks.gauge.generate import traces
from benchmarks.gauge.oracle import (
    BASE,
    bound10,
    leaderboard,
    mae,
    read_traces,
    valid_counterexample,
)
from examples.gauge import run
from leanresearch.discovery import read_search, search
from leanresearch.journal import Journal
from leanresearch.verification import Check, replay


class GaugeTests(unittest.TestCase):
    def test_committed_inputs(self):
        for name, seed, n in (("development", 73215, 6), ("holdout", 604921, 12)):
            self.assertEqual(json.loads((BASE / f"{name}.json").read_text()), traces(seed, n))
        self.assertEqual(mae(read_traces("holdout"), 0, 0)[0], 495)
        library = BASE / "library"
        snapshots = [read_search(p) for p in library.glob("*.json")]
        self.assertEqual(sum(len(s.hits) for s in snapshots), 30)
        for snapshot in snapshots:
            self.assertEqual(search(snapshot.query, cache=library), snapshot)

    def test_all_corners_and_equality(self):
        for p, q in product(range(-6, 7), repeat=2):
            self.assertEqual(bound10(p, q), abs(10 + p) + abs(q - p) + abs(q))
        self.assertEqual(bound10(2, 2), 14)
        self.assertTrue(valid_counterexample([2, -2, 1, -1, 1]))
        self.assertFalse(valid_counterexample([2, -2, 1, -1, -1]))
        self.assertFalse(valid_counterexample([3, -2, 1, -1, 1]))
        self.assertFalse(valid_counterexample([2, -2, 1, -1, 1.1]))

    def test_exact_workflow_against_independent_oracle(self):
        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "demo.db"
            with redirect_stdout(io.StringIO()):
                key = run(db)
            rows = Journal(db).entries(key)
        dev = read_traces("development")
        self.assertEqual(len(leaderboard(dev)), 60)
        expected, p, q = leaderboard(dev)[0]
        self.assertEqual(rows[4]["data"], {"metric": "mae", "p": p, "q": q})
        self.assertEqual(rows[2]["data"]["scores"][f"{p},{q}"]["mae"], str(expected))
        self.assertEqual(
            rows[-1]["data"]["scores"]["selected"]["mae"], str(mae(read_traces("holdout"), p, q)[1])
        )
        self.assertEqual([replay(Check(**rows[i]["data"])) for i in [1, 3]], ["refuted", "proved"])

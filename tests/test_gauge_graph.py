from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.gauge.oracle import bound10, leaderboard, mae, read_traces
from leanresearch.verification import Check, replay


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class GaugeGraphTests(unittest.TestCase):
    def test_freeze_then_confirm_against_independent_oracle(self):
        from examples import gauge_graph
        from scripts.compare_graph import direct, outcome

        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "gauge.db"
            with patch.object(gauge_graph, "confirm", wraps=gauge_graph.confirm) as confirm:
                paused = gauge_graph.run(db, "practice", pause=True)
                self.assertEqual(paused["status"], "paused")
                confirm.assert_not_called()
                chosen = paused["history"][paused["nomination"] - 1]
                final = gauge_graph.run(db, "practice", resume=True)
                confirm.assert_called_once_with(chosen)
            direct(db, "direct")
            self.assertEqual(outcome(db, "direct"), outcome(db, "practice"))

        dev = read_traces("development")
        _, p, q = leaderboard(dev)[0]
        self.assertEqual(chosen["inputs"], {"p": p, "q": q})
        self.assertEqual(final["history"], paused["history"])
        self.assertEqual(final["status"], "recommended")
        first_check, first, search, second_check, second = final["history"]
        names = {lead["hit"]["formal_name"] for lead in search["result"]}
        self.assertIn("Finset.abs_sum_le_sum_abs", names)
        for check, trial in ((first_check, first), (second_check, second)):
            self.assertEqual(check["inputs"], trial["inputs"])
            self.assertEqual(replay(Check(**check["result"])), "proved")
            self.assertLessEqual(bound10(**trial["inputs"]), 14)
            self.assert_scores(trial["result"], dev, **trial["inputs"])
        self.assert_scores(final["confirmation"]["evidence"], read_traces("holdout"), p, q)

    def assert_scores(self, experiment, rows, p, q):
        n, expected = mae(rows, p, q)
        self.assertEqual(sum(experiment["counts"].values()), n)
        self.assertEqual(experiment["baseline"], "persistence")
        scores = experiment["scores"]
        self.assertEqual(set(scores), {"candidate", "persistence"})
        self.assertEqual(scores["candidate"]["mae"], str(expected))
        self.assertEqual(scores["persistence"]["mae"], str(mae(rows, 0, 0)[1]))

    def test_tie_stops_before_discovery_or_holdout(self):
        from examples import gauge_graph

        with tempfile.TemporaryDirectory() as root, patch.object(gauge_graph, "DATA", Path(root)):
            (Path(root) / "development.json").write_text('{"flat": [1, 1, 1, 1]}')
            state = gauge_graph.run(Path(root) / "gauge.db", "tie")
        self.assertEqual(state["status"], "retained")
        self.assertEqual([s["tool"] for s in state["history"]], ["verification", "experiment"])
        self.assertIsNone(state["nomination"])
        self.assertIsNone(state["confirmation"])

from fractions import Fraction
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


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class ReviewedGaugeTests(unittest.TestCase):
    def test_refute_before_spending_a_run_then_confirm_only_the_best(self):
        from examples import gauge_reviewed as gauge

        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "study.db"
            with (
                patch.object(gauge, "policy", wraps=gauge.policy) as policy,
                patch.object(gauge, "compare", wraps=gauge.compare) as compare,
                patch.object(gauge, "diagnostic", wraps=gauge.diagnostic) as diagnostic,
                patch.object(gauge, "confirm", wraps=gauge.confirm) as confirm,
            ):
                paused = gauge.run(db, "practice", pause=True)
                self.assertEqual(paused["status"], "paused")
                confirm.assert_not_called()
                concerns = [view for (phase, view), _ in policy.call_args_list if phase == "argue"]
                self.assertEqual([v["stage"] for v in concerns], ["hypothesis"])
                rejected = concerns[0]["formalization"]["verification"]
                self.assertGreater(bound10(**rejected), 14)
                self.assertEqual(compare.call_count, 2)
                diagnostic.assert_called_once()
                dossier = paused["dossiers"]["two"]
                (comment,) = (c for c in dossier["comments"] if c["level"] == 3)
                self.assertEqual(comment["stage"], "experiment")
                self.assertEqual(comment["status"], "qualified")
                gains = dossier["diagnostics"][str(comment["id"])]["gain_by_gauge"]
                self.assertEqual({k for k, v in gains.items() if Fraction(v) < 0}, {"g01", "g04"})
                final = gauge.run(db, "practice", resume=True)
                confirm.assert_called_once()
                self.assertEqual(compare.call_count, 2)
                diagnostic.assert_called_once()
                self.assertEqual(final["dossiers"]["two"]["comments"], dossier["comments"])

        dev = read_traces("development")
        _, p, q = leaderboard(dev)[0]
        self.assertEqual(paused["nomination"], "two")
        self.assertEqual(
            sorted(map(Fraction, gains.values())),
            sorted(mae([row], 0, 0)[1] - mae([row], p, q)[1] for row in dev),
        )
        self.assertEqual(confirm.call_args.args[0]["inputs"], {"p": p, "q": q})
        self.assertEqual(set(paused["completed"]), {"one", "two"})
        for key, pair in [("one", (2, 0)), ("two", (p, q))]:
            score = paused["completed"][key]
            self.assertEqual(Fraction(score["value"]), mae(dev, *pair)[1])
            self.assertEqual(Fraction(score["reference"]), mae(dev, 0, 0)[1])

        self.assertEqual(final["status"], "recommended")
        scores = final["confirmation"]["evidence"]["scores"]
        rows = read_traces("holdout")
        self.assertEqual(Fraction(scores["candidate"]["mae"]), mae(rows, p, q)[1])
        self.assertEqual(Fraction(scores["persistence"]["mae"]), mae(rows, 0, 0)[1])

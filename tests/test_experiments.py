from decimal import Decimal
from fractions import Fraction
import tempfile
from pathlib import Path
import unittest

from leanresearch.experiments import backtest
from leanresearch.journal import Journal


class ExperimentTests(unittest.TestCase):
    def setUp(self):
        self.rules = {"persistence": lambda w: w[-1]}

    def test_boundaries_and_horizon(self):
        seen = []

        def record(w):
            seen.append(w)
            return w[-1]

        exp = backtest(
            {"first": [1, 2, 3, 4, 5], "second": [55, 58, 60, 65]},
            {"persistence": record},
            history=2,
            horizon=2,
        )
        self.assertEqual(seen, [(1, 2), (2, 3), (55, 58)])
        self.assertEqual(exp.counts, {"first": 2, "second": 1})
        self.assertEqual(exp.scores["persistence"].mae, 11 / 3)
        self.assertEqual(exp.scores["persistence"].worst_series_mae, 7)

    def test_future_changes_do_not_reach_prior_windows(self):
        def inputs(last):
            seen = []
            backtest(
                {"a": [1, 2, 3, last]}, {"persistence": lambda w: seen.append(w) or w[0]}, history=2
            )
            return seen

        self.assertEqual(inputs(4), inputs(9999))

    def test_matched_ties_and_exact_decimal_ranking(self):
        rules = {"10": lambda w: 1, "2": lambda w: 1, "0": lambda w: w[0]}
        out = backtest({"x": [Decimal("0.3"), 1, 2, 3]}, rules, history=1, baseline="0", exact=True)
        self.assertEqual(out.scores["0"].mae, Fraction(9, 10))
        self.assertEqual(out.best(), "0")
        tied = backtest({"x": [0, 1]}, rules, history=1, baseline="0", exact=True)
        self.assertEqual(tied.best(), "10")
        self.assertEqual(tied.best(tie_key=int), "2")
        with self.assertRaises(TypeError):
            backtest({"x": [1, 2.1]}, rules, history=1, baseline="0", exact=True)
        with self.assertRaisesRegex(ValueError, "exact mode"):
            backtest({"x": [1, 2]}, {"persistence": lambda w: 0.1}, history=1, exact=True)

    def test_validation(self):
        for n in (False, 0, 1.1, -1):
            with self.assertRaises(ValueError):
                backtest({"x": [0, 1]}, self.rules, history=n)
        with self.assertRaisesRegex(ValueError, "no eligible"):
            backtest({"x": [0, 1]}, self.rules, history=2)
        with self.assertRaisesRegex(ValueError, "baseline"):
            backtest({"x": [0, 1]}, self.rules, history=1, baseline="absent")
        with self.assertRaisesRegex(ValueError, "Nonfinite"):
            backtest({"x": [0, float("inf")]}, self.rules, history=1)
        for rule in (lambda w: float("nan"), lambda w: w[1], lambda w: True):
            with self.assertRaisesRegex(ValueError, "persistence failed on x at origin 0"):
                backtest({"x": [0, 1]}, {"persistence": rule}, history=1)

    def test_data_id_and_persistence(self):
        x = {"a": [1, 3, 6, 2], "b": [0, 1, 1]}
        y = dict(reversed(list(x.items())))
        exp = backtest(x, self.rules, history=1, exact=True)
        self.assertEqual(
            exp.fingerprint, backtest(y, self.rules, history=1, exact=True).fingerprint
        )
        y["a"] = [1, 3, 6, 4]
        self.assertNotEqual(
            exp.fingerprint, backtest(y, self.rules, history=1, exact=True).fingerprint
        )
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "runs.db"
            journal = Journal(path)
            journal.record("a", "experiment", "mae", exp)
            journal.record("b", "decision", "skip", {"because": "infeasible"})
            journal.record("a", "decision", "select", {"model": exp.best()})
            with self.assertRaises(ValueError):
                journal.record("a", "error", "bad", float("nan"))
            records = Journal(path).entries("a")
        self.assertEqual([r["kind"] for r in records], ["experiment", "decision"])
        self.assertEqual(records[0]["data"]["scores"]["persistence"]["mae"], "2")

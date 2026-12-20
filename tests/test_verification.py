import unittest
from unittest.mock import patch

import z3

from leanresearch.verification import check, replay


class VerificationTests(unittest.TestCase):
    def setUp(self):
        self.x, self.y = z3.Reals("x y")

    def test_entailment_and_refutation(self):
        x, y = self.x, self.y
        premises = [z3.Abs(x) <= 1, z3.Abs(y) <= 1]
        result = check(premises, z3.Abs(2 * x - y) <= 3)
        self.assertEqual(result.status, "proved")
        self.assertIsNone(result.witness)
        self.assertEqual(replay(result), result.status)
        result = check(premises, z3.Abs(2 * x - y) < 3)
        self.assertEqual(result.status, "refuted")
        self.assertEqual(set(result.witness), {"x", "y"})
        self.assertEqual(replay(result), result.status)

    def test_replay_does_not_share_the_process_solver_context(self):
        record = check([self.x > 0], self.x >= 0)
        with patch("z3.z3.main_ctx", side_effect=AssertionError("shared context")):
            self.assertEqual(replay(record), "proved")

    def test_no_vacuous_proof(self):
        for mode in ("prove", "exists"):
            result = check([self.x < 0, self.x >= 0], self.x == 7, mode=mode)
            self.assertEqual(result.status, "inconsistent")
            self.assertEqual(replay(result), result.status)
            self.assertIsNone(result.witness)

    def test_witness_is_exact(self):
        result = check([], 3 * self.x == 1, mode="exists")
        self.assertEqual(result.status, "feasible")
        self.assertEqual(replay(result), result.status)
        # Re-evaluate the serialized witness with the original equality.
        solver = z3.Solver()
        solver.from_string(
            f"(declare-const x Real)(assert (= x {result.witness['x']}))(assert (distinct (* 3 x) 1))"
        )
        self.assertEqual(solver.check(), z3.unsat)
        denied = check([self.x >= 0], self.x < 0, mode="exists")
        self.assertEqual(denied.status, "infeasible")
        self.assertEqual(replay(denied), denied.status)

    def test_unknown_is_preserved_in_both_stages(self):
        for answers in ([z3.unknown], [z3.sat, z3.unknown]):
            with patch.object(z3.Solver, "check", side_effect=answers), patch.object(
                z3.Solver, "reason_unknown", return_value="timeout"
            ):
                result = check([], self.x > 0)
                self.assertEqual(result.status, "unknown")
                self.assertIn("timeout", result.reason)
                self.assertIsNone(result.witness)

    def test_exhausted_budget_never_becomes_unbounded(self):
        with patch("leanresearch.verification.monotonic", side_effect=[0, 5]):
            result = check([], self.x == 2, timeout_ms=10)
        self.assertEqual(result.status, "unknown")
        self.assertIn("budget", result.reason)

    def test_reject_programming_mistakes(self):
        with self.assertRaises(TypeError):
            check([True], self.x > 0)
        with self.assertRaises(TypeError):
            check([], False)
        with self.assertRaises(ValueError):
            check([], self.x > 0, timeout_ms=0)
        with self.assertRaises(ValueError):
            check([], self.x > 0, mode="other")
        with self.assertRaises(ValueError):
            check([self.x > 0], z3.Bool("other", ctx=z3.Context()))

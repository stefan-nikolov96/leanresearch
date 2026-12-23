import unittest
from unittest.mock import patch

import z3

from leanresearch import reasoning
from leanresearch.verification import replay


class ReasoningTests(unittest.TestCase):
    def setUp(self):
        self.ctx = z3.Context()
        self.x = z3.Real("x", ctx=self.ctx)

    def test_zero_headroom_is_a_counterexample_to_strict_positivity(self):
        used = self.x
        premises = [used >= 0, used <= 4]
        headroom = 4 - used
        self.assertEqual(reasoning.prove(premises, headroom >= 0).status, "proved")
        violation = reasoning.counterexample(premises, headroom > 0)
        self.assertEqual(violation.status, "feasible")
        self.assertEqual(violation.witness, {"x": "4.0"})
        self.assertEqual(replay(violation), "feasible")
        self.assertEqual(reasoning.counterexample(premises, headroom >= 0).status, "infeasible")
        same = reasoning.equivalent(premises, headroom == 0, used == 4)
        self.assertEqual(same.status, "proved")
        different = reasoning.equivalent(premises, headroom, z3.Abs(headroom) + 1)
        self.assertEqual(different.status, "refuted")

    def test_impossible_domain_cannot_establish_a_claim(self):
        x = self.x
        impossible = [x <= 0, x > 0]
        self.assertEqual(reasoning.prove(impossible, x == 0).status, "inconsistent")
        self.assertEqual(reasoning.counterexample(impossible, x == 0).status, "inconsistent")
        self.assertEqual(reasoning.equivalent(impossible, x, x + 1).status, "inconsistent")
        self.assertEqual(reasoning.feasible(iter(impossible)).status, "infeasible")
        self.assertEqual(reasoning.optimize(impossible, x).status, "infeasible")

    def test_ambiguous_names_cannot_overwrite_witnesses_or_break_replay(self):
        flag = z3.Bool("x", ctx=self.ctx)
        conditions = [self.x == 3, flag]
        for call in (
            lambda: reasoning.feasible(conditions),
            lambda: reasoning.prove(conditions, self.x == 3),
            lambda: reasoning.optimize(conditions, self.x),
            lambda: reasoning.unsat_core({"value": conditions[0], "flag": flag}),
        ):
            with self.assertRaisesRegex(ValueError, "distinct names"):
                call()

    def test_conflicting_labels_are_independently_inconsistent(self):
        x = self.x
        clauses = {"x": x >= 1, "ceiling": x < 1, "other": x < 5}
        result = reasoning.unsat_core(clauses)
        self.assertEqual(result.status, "infeasible")
        self.assertIsNone(result.witness)
        solver = z3.Solver(ctx=self.ctx)
        solver.add(*(clauses[label] for label in result.core))
        self.assertEqual(solver.check(), z3.unsat)
        flag = z3.Bool("flag", ctx=self.ctx)
        valid = reasoning.unsat_core({"flag": z3.Not(flag)})
        self.assertEqual(valid.status, "feasible")
        self.assertEqual(valid.witness, {"flag": "false"})
        self.assertEqual(valid.core, ())

    def test_rational_bound_and_witness_are_exact(self):
        x = self.x
        third = z3.RealVal("1/3", ctx=self.ctx).sexpr()
        self.assertEqual(reasoning.feasible([3 * x == 1]).witness, {"x": third})
        best = reasoning.optimize(iter([3 * x <= 1]), x, direction="max")
        self.assertEqual(best.status, "optimal")
        self.assertEqual(best.bound, third)
        self.assertEqual(best.witness, {"x": third})
        i = z3.Int("i", ctx=self.ctx)
        minimum = reasoning.optimize([i > 0], 2 * i)
        self.assertEqual((minimum.status, minimum.bound), ("optimal", "2"))
        self.assertEqual(minimum.witness, {"i": "1"})

    def test_scaled_open_bound_uses_a_fractional_infinitesimal(self):
        x = self.x
        result = reasoning.optimize([x < 1], x / 2, direction="max")
        self.assertEqual(result.status, "unattained")
        self.assertEqual(result.bound, z3.RealVal("1/2", ctx=self.ctx).sexpr())
        self.assertIsNone(result.witness)

    def test_long_accumulation_preserves_the_original_variable_in_witnesses(self):
        x = self.x
        total = sum([x] * 1100)
        result = reasoning.optimize([x >= 1], total)
        self.assertEqual(result.witness, {"x": "1.0"})
        self.assertEqual(reasoning.unsat_core({"total": total == 1100}).witness, result.witness)

    def test_unattained_and_unbounded_have_no_optimal_witness(self):
        x = self.x
        for direction, strict in [("min", x > 0), ("max", x < 0)]:
            open_bound = reasoning.optimize([strict], x, direction=direction)
            self.assertEqual(open_bound.status, "unattained")
            self.assertEqual(open_bound.bound, "0")
            self.assertIsNone(open_bound.witness)
            unbounded = reasoning.optimize([], x, direction=direction)
            self.assertEqual(unbounded.status, "unbounded")
            self.assertIsNone(unbounded.bound)
            self.assertIsNone(unbounded.witness)

    def test_attainable_but_wrong_bound_is_not_reported(self):
        x = self.x
        with patch.object(z3.Optimize, "minimize", z3.Optimize.maximize):
            result = reasoning.optimize([x >= 0, x <= 1], x)
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.bound)
        self.assertIsNone(result.witness)

    def test_undecided_is_preserved_in_each_solver(self):
        x = self.x
        for solver, call in [
            (z3.Optimize, lambda: reasoning.optimize([x >= 0], x)),
            (z3.Solver, lambda: reasoning.optimize([x >= 0], x)),
            (z3.Solver, lambda: reasoning.unsat_core({"floor": x >= 0})),
        ]:
            with patch.object(solver, "check", return_value=z3.unknown), patch.object(
                solver, "reason_unknown", return_value="timeout"
            ):
                result = call()
            self.assertEqual(result.status, "unknown")
            self.assertIn("timeout", result.reason)
            self.assertIsNone(result.witness)

    def test_optimality_check_shares_the_time_budget(self):
        with patch("leanresearch.reasoning.monotonic", side_effect=[0, 5]):
            result = reasoning.optimize([self.x >= 0], self.x, timeout_ms=1000)
        self.assertEqual(result.status, "unknown")
        self.assertIn("budget", result.reason)

    def test_reject_unsupported_encodings_and_invalid_inputs(self):
        x = self.x
        i = z3.Int("i", ctx=self.ctx)
        for premises, objective in [([x < i], x), ([x * x <= 1], x), ([], x * x)]:
            with self.assertRaises(ValueError):
                reasoning.optimize(premises, objective)
        with self.assertRaises(ValueError):
            reasoning.optimize([], x, direction="bad")
        with self.assertRaises(ValueError):
            reasoning.optimize([z3.Real("y") < 0], x)
        with self.assertRaises(ValueError):
            reasoning.unsat_core({}, timeout_ms=0)
        with self.assertRaises(TypeError):
            reasoning.counterexample([], True)
        with self.assertRaises(TypeError):
            reasoning.equivalent([], True, False)
        with self.assertRaises(TypeError):
            reasoning.feasible([True])

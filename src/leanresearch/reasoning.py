"""Standalone Z3 queries over explicit premises. Values use exact SMT-LIB syntax."""
from __future__ import annotations

from dataclasses import dataclass
from time import monotonic
from typing import Iterable, Literal, Mapping

import z3

from .verification import Check, _constants, _witness, check


def prove(premises: Iterable[z3.BoolRef], claim: z3.BoolRef, *, timeout_ms=3000) -> Check:
    """Prove a claim or return a refuting witness, checking consistency first."""
    return check(premises, claim, timeout_ms=timeout_ms)


def counterexample(premises: Iterable[z3.BoolRef], claim: z3.BoolRef, *, timeout_ms=3000) -> Check:
    """Check feasibility of a violation. Inconsistent premises stay distinct."""
    if not z3.is_bool(claim):
        raise TypeError("Expected a Z3 Boolean claim")
    return check(premises, z3.Not(claim), mode="exists", timeout_ms=timeout_ms)


def equivalent(
    premises: Iterable[z3.BoolRef], left: z3.ExprRef, right: z3.ExprRef, *, timeout_ms=3000
) -> Check:
    """Test equality of two expressions throughout the given domain."""
    if not z3.is_expr(left) or not z3.is_expr(right):
        raise TypeError("Expected two Z3 expressions")
    if left.ctx != right.ctx or left.sort() != right.sort():
        raise ValueError("Both expressions must have the same Z3 context and sort")
    return prove(premises, left == right, timeout_ms=timeout_ms)


def _constraints(premises, timeout_ms, ctx=None):
    if type(timeout_ms) is not int or not 1 <= timeout_ms <= 2_147_483_647:
        raise ValueError("timeout_ms must be a positive 32-bit integer")
    formulas = tuple(premises)
    for formula in formulas:
        if not z3.is_bool(formula):
            raise TypeError("Expected Z3 Boolean premises")
        ctx = ctx or formula.ctx
        if formula.ctx != ctx:
            raise ValueError("All expressions must use the same Z3 context")
    return formulas


def feasible(premises: Iterable[z3.BoolRef], *, timeout_ms=3000) -> Check:
    """Find a joint witness or report that the constraints are infeasible or undecided."""
    formulas = _constraints(premises, timeout_ms)
    claim = z3.And(*formulas) if formulas else z3.BoolVal(True)
    return check([], claim, mode="exists", timeout_ms=timeout_ms)


@dataclass(frozen=True)
class Result:
    status: str
    witness: dict[str, str] | None = None
    reason: str | None = None
    bound: str | None = None
    core: tuple[str, ...] = ()


def unsat_core(premises: Mapping[str, z3.BoolRef], *, timeout_ms=3000) -> Result:
    """Return conflicting labels in input order, without a minimality guarantee."""
    if not isinstance(premises, Mapping):
        raise TypeError("Expected a mapping from labels to Z3 Boolean premises")
    if not all(isinstance(name, str) and name.strip() for name in premises):
        raise ValueError("Expected nonempty premise labels")
    formulas = _constraints(premises.values(), timeout_ms)
    variables = _constants(formulas)
    solver = z3.Solver(ctx=formulas[0].ctx if formulas else None)
    solver.set(timeout=timeout_ms)
    answer = solver.check(*formulas)
    if answer == z3.unknown:
        return Result("unknown", reason=solver.reason_unknown())
    if answer == z3.sat:
        return Result("feasible", witness=_witness(solver.model(), variables))
    conflict = set(solver.unsat_core())
    return Result("infeasible", core=tuple(k for k, v in premises.items() if v in conflict))


def optimize(
    premises: Iterable[z3.BoolRef],
    objective: z3.ArithRef,
    *,
    direction: Literal["min", "max"] = "min",
    timeout_ms=3000,
) -> Result:
    """Optimize quantifier-free linear reals or integers, using one arithmetic sort.

    A finite bound may be unattained. Only an independently checked, attained
    optimum comes with a witness.
    """
    if direction not in ("min", "max"):
        raise ValueError("direction must be min or max")
    if not z3.is_arith(objective):
        raise TypeError("Expected a Z3 arithmetic objective")
    ctx = objective.ctx
    formulas = _constraints(premises, timeout_ms, ctx)
    variables = _constants((*formulas, objective))
    goal = z3.Goal(ctx=ctx)
    goal.add(*(z3.simplify(f) for f in formulas))
    goal.add(z3.simplify(objective) == z3.FreshConst(objective.sort()))
    logic = "is-qflia" if z3.is_int(objective) else "is-qflra"
    if not z3.Probe(logic, ctx=ctx)(goal):
        raise ValueError("Expected quantifier-free linear integers or linear reals")

    solver = z3.Optimize(ctx=ctx)
    solver.add(*formulas)
    minimum = direction == "min"
    handle = solver.minimize(objective) if minimum else solver.maximize(objective)
    deadline = monotonic() + timeout_ms / 1000
    solver.set(timeout=timeout_ms)
    answer = solver.check()
    if answer == z3.unknown:
        return Result("unknown", reason=solver.reason_unknown())
    if answer == z3.unsat:
        return Result("infeasible")

    # Z3 exposes the coefficients of infinity, the finite bound and an infinitesimal.
    lower, upper = handle.lower_values(), handle.upper_values()
    if any(not a.eq(b) for a, b in zip(lower, upper)):
        return Result("unknown", reason="optimization bounds disagree")
    infinity, value, epsilon = lower
    if z3.is_true(z3.simplify(infinity != 0)):
        return Result("unbounded")
    strict = z3.is_true(z3.simplify(epsilon != 0))
    if minimum:
        limit = objective > value if strict else objective >= value
    else:
        limit = objective < value if strict else objective <= value
    remaining = int((deadline - monotonic()) * 1000)
    if remaining < 1:
        return Result("unknown", reason="time budget exhausted by optimization")
    confirmed = prove(formulas, limit, timeout_ms=remaining)
    if confirmed.status != "proved":
        return Result("unknown", reason=confirmed.reason or "bound failed independent check")
    if strict:
        return Result("unattained", bound=value.sexpr())
    model = solver.model()
    if not z3.is_true(model.eval(z3.And(*formulas, objective == value), model_completion=True)):
        return Result("unknown", reason="model did not attain the bound")
    return Result("optimal", witness=_witness(model, variables), bound=value.sexpr())

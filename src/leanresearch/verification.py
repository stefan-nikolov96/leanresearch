"""Separate logical consequence from existence for closed Z3 verification problems."""
from __future__ import annotations

from dataclasses import dataclass
from time import monotonic
from typing import Iterable, Literal

import z3


@dataclass(frozen=True)
class Check:
    mode: str
    status: str
    witness: dict[str, str] | None
    reason: str | None
    premises_smt2: str
    test_smt2: str
    z3_version: str
    timeout_ms: int


def _constants(expressions):
    """Collect even unconstrained constants. SMT replay and witness keys need unique names."""
    stack = list(expressions)
    variables = {}
    seen = set()
    while stack:
        term = stack.pop()
        if term.get_id() in seen:
            continue
        seen.add(term.get_id())
        if z3.is_const(term) and term.decl().kind() == z3.Z3_OP_UNINTERPRETED:
            name = term.sexpr()
            if name in variables:
                raise ValueError("Give free constants distinct names across sorts")
            variables[name] = term
        stack.extend(term.children())
    return variables


def _witness(model, variables):
    return {
        name: model.eval(term, model_completion=True).sexpr()
        for name, term in sorted(variables.items())
    }


def check(
    premises: Iterable[z3.BoolRef],
    claim: z3.BoolRef,
    *,
    mode: Literal["prove", "exists"] = "prove",
    timeout_ms: int = 3000,
) -> Check:
    """Check assumptions first, then seek a counterexample or a feasible witness.

    Use free constants to express the unknowns. A proof means entailment in the
    supplied encoding only. Model values remain exact SMT-LIB expressions.
    """
    if mode not in ("prove", "exists"):
        raise ValueError("mode must be prove or exists")
    if type(timeout_ms) is not int or not 1 <= timeout_ms <= 2_147_483_647:
        raise ValueError("timeout_ms must be a positive 32-bit integer")
    constraints = tuple(premises)
    if not all(isinstance(item, z3.BoolRef) for item in (*constraints, claim)):
        raise TypeError("Pass Z3 Boolean formulas, not Python booleans")
    if any(item.ctx != claim.ctx for item in constraints):
        raise ValueError("All formulas must use the same Z3 context")
    variables = _constants((*constraints, claim))
    solver = z3.Solver(ctx=claim.ctx)
    solver.add(*constraints)
    base = solver.to_smt2()
    test = z3.Not(claim) if mode == "prove" else claim
    deadline = monotonic() + timeout_ms / 1000
    solver.set(timeout=timeout_ms)
    prior = solver.check()
    why = solver.reason_unknown() if prior == z3.unknown else None
    solver.add(test)
    full = solver.to_smt2()

    def result(status, witness=None, reason=None):
        return Check(mode, status, witness, reason, base, full, z3.get_version_string(), timeout_ms)

    if prior == z3.unsat:
        return result("inconsistent", reason="No model satisfies the premises")
    if prior == z3.unknown:
        return result("unknown", reason=f"premises: {why}")
    remaining = int((deadline - monotonic()) * 1000)
    if remaining < 1:
        return result("unknown", reason="time budget exhausted by premises")
    solver.set(timeout=remaining)
    answer = solver.check()
    if answer == z3.unknown:
        return result("unknown", reason=solver.reason_unknown())
    if answer == z3.unsat:
        return result("proved" if mode == "prove" else "infeasible")
    status = "refuted" if mode == "prove" else "feasible"
    return result(status, _witness(solver.model(), variables))


def replay(record: Check) -> str:
    """Re-solve the two stored SMT-LIB inputs from a trusted local check.

    Returns the newly computed status so callers can compare it with the original.
    A solver can choose a different satisfying model or timeout on another machine.
    """
    if record.mode not in ("prove", "exists") or not 1 <= record.timeout_ms <= 2_147_483_647:
        raise ValueError("Invalid recorded mode or timeout")
    # Concurrent branches must not share Z3's process-wide default context.
    ctx = z3.Context()
    deadline = monotonic() + record.timeout_ms / 1000
    for premise, script in ((True, record.premises_smt2), (False, record.test_smt2)):
        solver = z3.Solver(ctx=ctx)
        solver.from_string(script)
        remaining = int((deadline - monotonic()) * 1000)
        if remaining < 1:
            return "unknown"
        solver.set(timeout=remaining)
        answer = solver.check()
        if answer == z3.unknown:
            return "unknown"
        if premise and answer == z3.unsat:
            return "inconsistent"
    if record.mode == "prove":
        return "proved" if answer == z3.unsat else "refuted"
    return "infeasible" if answer == z3.unsat else "feasible"

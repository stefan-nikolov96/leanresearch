"""Practice an offline research loop with a deterministic policy and the public gauge holdout."""

import argparse
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
from pathlib import Path

import z3

from leanresearch.discovery import match
from leanresearch.experiments import backtest
from leanresearch.graph import Action, Finish, run_research
from leanresearch.verification import check

if __package__:
    from .gauge import DATA, change10, forecast
else:
    from gauge import DATA, change10, forecast


def verify(p, q):
    # Isolate generated SMT identifiers from earlier checks in the same process.
    errors = z3.Reals("e0 e1 e2", ctx=z3.Context())
    return check([z3.Abs(e) <= 1 for e in errors], z3.Abs(change10(p, q, *errors)) <= 14)


def compare(raw, p, q):
    traces = json.loads(raw, parse_float=Decimal)
    rules = {"persistence": lambda w: w[-1], "candidate": forecast(p, q)}
    return backtest(traces, rules, history=3, exact=True)


def confirm(step):
    raw = (DATA / "holdout.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != (DATA / "holdout.sha256").read_text().strip():
        raise ValueError("Unexpected holdout data")
    result = compare(raw, **step["inputs"])
    improved = result.scores["candidate"].mae < result.scores["persistence"].mae
    return {"accept": improved, "evidence": result}


def decide(state):
    history = state["history"]
    if not history:
        return Action("verification", "Check the 1.4 bound for one change.", {"p": 2, "q": 0})

    last = history[-1]
    if last["error"]:
        return Finish("Keep persistence because the tool failed.")
    result = last["result"]
    if last["tool"] == "verification" and result["status"] == "proved":
        return Action("experiment", "Compare the certified rule with persistence.", last["inputs"])

    trials = [s for s in history if s["tool"] == "experiment"]
    if last["tool"] == "experiment" and len(trials) == 1:
        scores = result["scores"]
        if Fraction(scores["candidate"]["mae"]) >= Fraction(scores["persistence"]["mae"]):
            return Finish("One change did not improve MAE. Stop before extending the trend.")
        return Action(
            "discovery",
            "One change helped. Look for a sensitivity bound for two changes.",
            {"query": "absolute value sum"},
        )
    if last["tool"] == "discovery":
        if any(m["hit"]["formal_name"] == "Finset.abs_sum_le_sum_abs" for m in result):
            return Action(
                "verification",
                "The triangle inequality suggests cancelling the middle error. Check p = q.",
                {"p": 2, "q": 2},
            )
    if not trials:
        return Finish("No rule has a proved sensitivity bound.")
    best = min(trials, key=lambda s: Fraction(s["result"]["scores"]["candidate"]["mae"]))
    return Finish("Lowest development MAE among tested safe rules.", nomination=best["step"])


def task():
    """Common inputs for the graph example and direct execution check."""
    return dict(
        question="Can a rule with sensitivity at most 1.4 beat persistence on gauge MAE?",
        hypotheses=[
            "Extrapolating the last change beats persistence.",
            "Extrapolating two changes beats using just one.",
        ],
        budget=5,
        decide=decide,
        tools={
            "verification": verify,
            "discovery": lambda query: match(query, cache=DATA / "library"),
            "experiment": lambda p, q: compare((DATA / "development.json").read_bytes(), p, q),
        },
        confirm=confirm,
    )


def run(database, run_id, *, resume=False, pause=False):
    return run_research(database, run_id, **task(), resume=resume, pause=pause)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(".leanresearch/gauge-graph.db"))
    parser.add_argument("--run-id", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pause", action="store_true", help="stop before confirmation")
    mode.add_argument("--resume", action="store_true", help="confirm a frozen nomination")
    args = parser.parse_args()
    print(json.dumps(run(args.db, args.run_id, resume=args.resume, pause=args.pause), indent=2))

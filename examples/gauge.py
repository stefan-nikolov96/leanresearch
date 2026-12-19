"""From a saved Lean Finder lead to a Z3 certificate and an exact forecast comparison."""
import argparse
from decimal import Decimal
import hashlib
from itertools import product
import json
from pathlib import Path
from uuid import uuid4

import z3

from leanresearch.discovery import match
from leanresearch.experiments import backtest
from leanresearch.journal import Journal
from leanresearch.verification import check

DATA = Path(__file__).resolve().parents[1] / "benchmarks" / "gauge"


def change10(p, q, e0, e1, e2):
    return 10 * e0 + p * (e0 - e1) + q * (e1 - e2)


def forecast(p, q):
    return lambda w: change10(p, q, *reversed(w)) / 10


def run(database):
    journal = Journal(database)
    key = uuid4().hex

    def save(kind, question, result):
        journal.record(key, kind, question, result)

    query = "absolute value sum"
    leads = match(query, cache=DATA / "library")
    save("discovery", query, leads)
    print("Research leads", [m.hit.formal_name for m in leads])
    # Collect coefficients, apply the triangle inequality and choose aligned signs
    # to attain the bound. Check the original expression separately in Z3.
    errors = z3.Reals("e0 e1 e2")
    box = [z3.Abs(x) <= 1 for x in errors]
    p, q = z3.Ints("p q")
    small = check([*box, z3.Abs(p) <= 2, z3.Abs(q) <= 2], z3.Abs(change10(p, q, *errors)) <= 14)
    save("verification", "Are all small coefficients safe?", small)
    print("Small coefficients", small.status, small.witness)

    grid = {
        f"{p},{q}": (p, q)
        for p, q in product(range(-6, 7), repeat=2)
        if abs(10 + p) + abs(q - p) + abs(q) <= 14
    }
    dev = json.loads((DATA / "development.json").read_text(), parse_float=Decimal)
    fits = backtest(
        dev, {k: forecast(*v) for k, v in grid.items()}, baseline="0,0", history=3, exact=True
    )
    save("experiment", "Development MAE for admissible pairs", fits)
    name = fits.best(tie_key=grid.__getitem__)
    winner = grid[name]
    cert = check(box, z3.Abs(change10(*winner, *errors)) <= 14)
    save("verification", f"Does {winner} meet the 1.4 bound?", cert)
    if cert.status != "proved":
        raise RuntimeError(f"Selected pair is uncertified: {cert.status}")
    save("selection", "Locked before test", {"p": winner[0], "q": winner[1], "metric": "mae"})
    print("Selected", winner, "development MAE", float(fits.scores[name].mae))

    raw = (DATA / "holdout.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != (DATA / "holdout.sha256").read_text().strip():
        raise ValueError("Unexpected holdout data")
    test = json.loads(raw, parse_float=Decimal)
    final = backtest(
        test, {"persistence": lambda w: w[-1], "selected": forecast(*winner)}, history=3, exact=True
    )
    save("experiment", "Holdout comparison", final)
    print("Holdout MAE", {k: float(v.mae) for k, v in final.scores.items()})
    print("Evidence", database, key)
    return key


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(".leanresearch/gauge.db"))
    run(parser.parse_args().db)

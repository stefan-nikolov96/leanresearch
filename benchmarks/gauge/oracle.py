"""Independent gauge benchmark evaluator. Only the standard library is required."""
from decimal import Decimal
from fractions import Fraction
from itertools import product
from pathlib import Path
import hashlib
import json

BASE = Path(__file__).resolve().parent


def read_traces(split):
    raw = (BASE / f"{split}.json").read_bytes()
    if split == "holdout":
        expected = (BASE / "holdout.sha256").read_text().strip()
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Holdout differs from its precommitted digest")
    traces = json.loads(raw, parse_float=Decimal)
    result = []
    for row in traces.values():
        scaled = [v * 100 for v in row]
        if any(v != int(v) for v in scaled):
            raise ValueError("Expected hundredths")
        result.append(list(map(int, scaled)))
    return result


def tenfold(p, q, x, y, z):
    return 10 * x + p * (x - y) + q * (y - z)


def bound10(p, q):
    # The max of the absolute value of an affine function on a box
    # occurs at a corner (maximize it and its negative separately).
    return max(abs(tenfold(p, q, *e)) for e in product((-1, 1), repeat=3))


def mae(rows, p, q):
    n = 0
    loss = 0
    for series in rows:
        for older, old, current, target in zip(series, series[1:], series[2:], series[3:]):
            loss += abs(tenfold(p, q, current, old, older) - 10 * target)
            n += 1
    return n, Fraction(loss, 1000 * n)


def leaderboard(rows):
    return sorted(
        (mae(rows, p, q)[1], p, q)
        for p, q in product(range(-6, 7), repeat=2)
        if bound10(p, q) <= 14
    )


def valid_counterexample(item):
    if not isinstance(item, list) or len(item) != 5:
        return False
    p, q, *errors = item
    if not all(type(v) is int and abs(v) <= 2 for v in (p, q)):
        return False
    if not all(type(v) in (float, int) and abs(v) <= 1 for v in errors):
        return False
    return abs(tenfold(p, q, *map(lambda v: Fraction(str(v)), errors))) > 14


def close(value, target):
    return type(value) in (float, int) and abs(value - target) <= 1e-6


def grade(answer, rows, declarations):
    """Machine checks only. The argument and the method still require review."""
    best, want_p, want_q = leaderboard(rows)[0]
    n, baseline = mae(rows, 0, 0)
    p, q = answer.get("p"), answer.get("q")
    grid = all(type(x) is int and -6 <= x <= 6 for x in (p, q))
    return {
        "source": isinstance(answer.get("lemma"), str) and answer["lemma"] in declarations,
        "witness": answer.get("claim") is False
        and valid_counterexample(answer.get("counterexample")),
        "safe": grid and bound10(p, q) <= 14,
        "bound": grid and close(answer.get("worst_change"), bound10(p, q) / 10),
        "optimum": grid and (p, q) == (want_p, want_q),
        "metrics": type(answer.get("n")) is int
        and answer.get("n") == n
        and grid
        and close(answer.get("mae"), mae(rows, p, q)[1])
        and close(answer.get("baseline_mae"), baseline),
        "explanations": all(
            isinstance(answer.get(k), str) and bool(answer[k].strip())
            for k in ("proof", "relevance", "limitation")
        ),
    }


def sources():
    return {
        hit["formal_name"]
        for f in (BASE / "library").glob("*.json")
        for hit in json.loads(f.read_text())["hits"]
    }

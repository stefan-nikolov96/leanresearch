"""Audit the richer, optional evidence collected in the original tool arm."""
from dataclasses import asdict
from hashlib import sha256
from itertools import product
import json

import z3

from benchmarks.gauge.oracle import BASE, bound10, leaderboard, mae, valid_counterexample
from leanresearch.discovery import read_search
from leanresearch.verification import Check, replay


def library():
    """Identify a hit by its complete stored statement and provenance."""
    for path in sorted((BASE / "library").glob("*.json")):
        record = read_search(path)
        for hit in record.hits:
            yield dict(source_query=record.query, version=record.version, hit=asdict(hit))


def matches_source(matches, lemma):
    saved = list(library())
    return any(m["hit"]["formal_name"] == lemma for m in matches) and all(
        {key: m[key] for key in ("source_query", "version", "hit")} in saved for m in matches
    )


def matches_experiment(record, dev):
    # The first pilot used three label formats, including an offset of six.
    offset = 6 if record["baseline"] == "06,06" else 0

    def pair(label):
        p, q = label.strip("()").split(",")
        return int(p) - offset, int(q) - offset

    scores = record["scores"]
    expected = {(p, q): loss for loss, p, q in leaderboard(dev)}
    counts = {f"g{i:02d}": len(row) - 3 for i, row in enumerate(dev, 1)}
    raw = json.loads((BASE / "development.json").read_text())
    fingerprint = sha256(json.dumps(raw, sort_keys=True, separators=(",", ":")).encode())
    if (
        (record["history"], record["horizon"], record["counts"], record["fingerprint"])
        != (3, 1, counts, fingerprint.hexdigest())
        or record["baseline"] not in scores
        or pair(record["baseline"]) != (0, 0)
    ):
        return False
    if len(scores) != len(expected) or set(map(pair, scores)) != set(expected):
        return False

    def near(value, want):
        return type(value) in (float, int) and abs(value - float(want)) <= 1e-10

    for label, row in scores.items():
        key = pair(label)
        series = {k: mae([xs], *key)[1] for k, xs in zip(counts, dev)}
        if not (
            near(row["mae"], expected[key])
            and near(row["worst_series_mae"], max(series.values()))
            and row["per_series"].keys() == series.keys()
            and all(near(row["per_series"][k], val) for k, val in series.items())
        ):
            return False
    return True


def equivalent(left, right):
    solver = z3.Solver()
    solver.set(timeout=3000)
    solver.add(z3.Xor(left, right))
    return solver.check() == z3.unsat


def matches_check(record, answer):
    """Check the actual domain and predicate separately, including outside the box.

    The pilot records use e0, e1, e2 and append the negated claim as the
    final assertion. Two *different* correct claims can both give UNSAT
    on the box, so testing equivalence of only the full queries is vacuous.
    """
    check = Check(**record)
    if check.mode != "prove" or check.status not in ("proved", "refuted"):
        return False
    if not 1 <= check.timeout_ms <= 3000 or replay(check) != check.status:
        return False
    errors = z3.Reals("e0 e1 e2")
    e0, e1, e2 = errors
    box = z3.And(*[z3.Abs(x) <= 1 for x in errors])
    premises = list(z3.parse_smt2_string(check.premises_smt2))
    test = list(z3.parse_smt2_string(check.test_smt2))
    if not test or not all(equivalent(z3.And(*part), box) for part in (premises, test[:-1])):
        return False

    def violation(p, q, threshold=14):
        return z3.Abs((10 + p) * e0 + (q - p) * e1 - q * e2) > threshold

    if check.status == "proved":
        p, q = answer["p"], answer["q"]
        return check.witness is None and equivalent(test[-1], violation(p, q, bound10(p, q)))

    if not valid_counterexample(answer["counterexample"]):
        return False
    a, b = answer["counterexample"][:2]
    targets = (
        violation(a, b),
        z3.Or(*[violation(i, j) for i, j in product(range(-2, 3), repeat=2)]),
    )
    if not any(equivalent(test[-1], target) for target in targets):
        return False
    # Solver witnesses may differ from the example printed in the answer.
    if not check.witness or set(check.witness) != {"e0", "e1", "e2"}:
        return False
    solver = z3.Solver()
    solver.set(timeout=3000)
    solver.add(*test)
    for var in errors:
        value = check.witness[str(var)]
        (expr,) = z3.parse_smt2_string(f"(assert (= e {value}))", decls={"e": var})
        if not z3.is_rational_value(z3.simplify(expr.arg(1))):
            return False
        solver.add(expr)
    return solver.check() == z3.sat


def audit_journal(entries, answer, dev):
    """The pilot asked for one search, one comparison and two checks."""
    try:
        (search,) = [e["data"] for e in entries if e["kind"] == "discovery"]
        (experiment,) = [e["data"] for e in entries if e["kind"] == "experiment"]
        checks = [e["data"] for e in entries if e["kind"] == "verification"]
        return (
            matches_source(search, answer["lemma"])
            and matches_experiment(experiment, dev)
            and sorted(c["status"] for c in checks) == ["proved", "refuted"]
            and all(matches_check(c, answer) for c in checks)
        )
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, z3.Z3Exception):
        return False

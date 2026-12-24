"""Descriptive comparisons of journaled measurements, without evaluator calls."""

from fractions import Fraction
from itertools import combinations
from math import isclose
from statistics import mean

from .criteria import finite_number
from .journal import _evidence_json


_CONDITIONS = {
    "dataset": ("dataset", "data", "fingerprint"),
    "split": ("split",),
    "objective": ("objective",),
    "count": ("count", "counts", "n", "sample_size", "n_samples"),
}
_RESERVED = {name for names in _CONDITIONS.values() for name in names} | {"observations"}


def _changes(before, after, path):
    if isinstance(before, dict) and isinstance(after, dict):
        for key in sorted(before.keys() | after.keys()):
            if key not in before:
                yield dict(path=path + [key], after=after[key])
            elif key not in after:
                yield dict(path=path + [key], before=before[key])
            else:
                yield from _changes(before[key], after[key], path + [key])
    elif _evidence_json(before) != _evidence_json(after):
        yield dict(path=path, before=before, after=after)


def _conditions(row):
    inputs = row["inputs"]
    result = row["result"] if isinstance(row["result"], dict) else {}
    context = {"evaluator": inputs.get("evaluator")}
    for label, names in _CONDITIONS.items():
        # Keep each declaration separate. A shared dataset name can hide a changed fingerprint.
        fields = (result, result.get("metrics"))
        if label != "count":
            fields += (inputs.get("candidate"),)
        context[label] = [
            (i, name, field[name])
            for i, field in enumerate(fields)
            if isinstance(field, dict)
            for name in names
            if name in field and field[name] not in (None, "", [], {})
        ]
    return context


def _measurements(row):
    result = row["result"]
    if not isinstance(result, dict):
        result = {"value": result}
    fields = result.get("metrics", result)
    # A full backtest has multiple rules. Its only top-level numbers are window settings.
    if fields is result and {"scores", "history", "horizon", "fingerprint"} <= result.keys():
        fields = {}
    if not isinstance(fields, dict):
        fields = {}
    metrics = {k: v for k, v in fields.items() if k not in _RESERVED and finite_number(v)}
    observations = result.get("observations", fields.get("observations", {}))
    if not isinstance(observations, dict) or observations.keys() - metrics.keys():
        observations = None
    return metrics, observations


def _paired(left, right, before, after):
    if not isinstance(left, dict) or not isinstance(right, dict) or left.keys() != right.keys():
        raise ValueError("expected identical observation IDs")
    if len(left) < 2:
        raise ValueError("need at least two observations")
    for cases, value in ((left, before), (right, after)):
        if not all(finite_number(x) for x in cases.values()):
            raise ValueError("expected numeric observations")
        if not isclose(mean(cases.values()), value, rel_tol=1e-12):
            raise ValueError("observation mean differs from the reported metric")

    # Exact sums keep a small residual when a large contribution is removed.
    deltas = {key: Fraction(str(right[key])) - Fraction(str(left[key])) for key in sorted(left)}
    total = sum(deltas.values())
    if (total > 0) != (after > before) or (total < 0) != (after < before):
        raise ValueError("observation changes disagree with the reported direction")
    remaining = {key: (total - delta) / (len(left) - 1) for key, delta in deltas.items()}
    return dict(
        n=len(left),
        leave_one_out=dict(
            min=float(min(remaining.values())),
            max=float(max(remaining.values())),
            reversals=[key for key, delta in remaining.items() if delta * total < 0],
            ties=[key for key, delta in remaining.items() if total and not delta],
        ),
    )


def _tradeoff(deltas, directions):
    improved, worsened = [], []
    for name, delta in deltas.items():
        if name in directions and delta:
            if (delta > 0) == (directions[name] == "max"):
                improved.append(name)
            else:
                worsened.append(name)
    if improved and worsened:
        return dict(improved=improved, worsened=worsened)


def _compare(left, right, changes, directions):
    warnings = []
    matched = True
    a, b = _conditions(left), _conditions(right)
    for name in a:
        if _evidence_json(a[name]) != _evidence_json(b[name]):
            warnings.append(f"{name} differs or is missing on one side")
            matched = False
        elif not a[name] and name != "count":
            warnings.append(f"Unknown {name}")

    first, obs_a = _measurements(left)
    second, obs_b = _measurements(right)
    metrics, deltas = {}, {}
    for name in sorted(first.keys() | second.keys() | directions.keys()):
        if name not in first or name not in second:
            warnings.append(f"{name} missing or nonnumeric")
            continue
        before, after = first[name], second[name]
        try:
            delta = after - before
            if not finite_number(delta):
                raise OverflowError
        except OverflowError:
            warnings.append(f"{name} change exceeds numeric range")
            continue
        try:
            percent = float(100 * Fraction(delta) / abs(Fraction(before))) if before else None
        except OverflowError:
            warnings.append(f"{name} percent exceeds numeric range")
            percent = None
        metrics[name] = dict(delta=delta, percent=percent)
        if not matched:
            continue
        if obs_a is None or obs_b is None:
            warnings.append(f"{name} expected observations keyed by metric")
            continue
        if name in obs_a or name in obs_b:
            try:
                metrics[name]["paired"] = _paired(obs_a.get(name), obs_b.get(name), before, after)
            except (ValueError, OverflowError) as error:
                warnings.append(f"{name} pairing unavailable: {error}")
                continue
        deltas[name] = delta
    if not metrics:
        warnings.append("No shared numeric metrics")

    pair = dict(
        id=right["id"],
        changes=changes,
        metrics=metrics,
        warnings=warnings,
        tradeoff=_tradeoff(deltas, directions),
    )
    return pair, deltas


def analyze_comparison(rows, directions):
    """Only recorded, one-parameter contrasts contribute to sensitivity."""
    if directions is None:
        directions = {}
    if not isinstance(directions, dict) or not all(
        isinstance(k, str) and k.strip() and v in ("min", "max") for k, v in directions.items()
    ):
        raise ValueError("Expected metric names mapped to min or max")
    comparisons, sensitivity = [], []
    for left, right in combinations(rows, 2):
        before, after = (row["inputs"].get("candidate") for row in (left, right))
        changes = list(_changes(before, after, []))
        isolated = len(changes) == 1 and all(
            isinstance(changes[0].get(side), (int, float, str)) for side in ("before", "after")
        )
        if left is not rows[0] and not isolated:
            continue
        pair, deltas = _compare(left, right, changes, directions)
        if left is rows[0]:
            comparisons.append(pair)
        if isolated and deltas:
            sensitivity.append(dict(ids=[left["id"], right["id"]], **changes[0], deltas=deltas))
    return dict(
        baseline=rows[0]["id"],
        directions=dict(directions),
        rows=rows,
        comparisons=comparisons,
        sensitivity=sensitivity,
    )

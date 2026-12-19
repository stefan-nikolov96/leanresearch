"""Backtest fixed forecasting rules against an identical set of origins."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from decimal import Decimal
from fractions import Fraction
from math import fsum, isfinite
from typing import Callable, Iterable, Mapping

Number = float | Fraction
Series = Mapping[str, Iterable[int | float | Decimal | Fraction]]
Rule = Callable[[tuple[Number, ...]], int | float | Decimal | Fraction]


@dataclass(frozen=True)
class Score:
    mae: Number
    worst_series_mae: Number
    per_series: dict[str, Number]


@dataclass(frozen=True)
class Experiment:
    fingerprint: str
    horizon: int
    history: int
    counts: dict[str, int]
    scores: dict[str, Score]
    baseline: str
    exact: bool = False

    def best(self, metric: str = "mae", *, tie_key: Callable | None = None) -> str:
        """Include the baseline. Break ties by an explicit key, then by label."""
        if metric not in ("mae", "worst_series_mae"):
            raise ValueError("Expected mae or worst_series_mae")
        return min(
            self.scores,
            key=lambda k: (getattr(self.scores[k], metric), tie_key(k) if tie_key else k, k),
        )


def _number(value, exact):
    if isinstance(value, (bool, str, bytes)):
        raise TypeError("Expected a numeric value")
    if exact:
        if not isinstance(value, (int, Fraction, Decimal)):
            raise TypeError(
                "For exact mode use int, Decimal or Fraction. Load JSON with parse_float=Decimal"
            )
        if isinstance(value, Decimal) and not value.is_finite():
            raise ValueError("Nonfinite observation or prediction")
        return Fraction(value)
    number = float(value)
    if not isfinite(number):
        raise ValueError("Nonfinite observation or prediction")
    return number


def backtest(
    series: Series,
    rules: Mapping[str, Rule],
    *,
    history: int,
    horizon: int = 1,
    baseline: str = "persistence",
    exact: bool = False,
) -> Experiment:
    """Compare pure rules using an immutable oldest-first window per origin.

    With horizon=1 the target immediately follows the window. Only the caller
    controls any fitting data used outside that window. Pool errors by observation
    count, without skipping prediction failures. Exact mode supplies Fractions to
    the rules and rejects float inputs and outputs to avoid false precision.
    """
    if any(type(n) is not int or n < 1 for n in (history, horizon)):
        raise ValueError("history and horizon must be positive integers")
    if not series or not rules or baseline not in rules:
        raise ValueError("Supply series, rules and a named baseline in rules")
    if not all(isinstance(k, str) and k.strip() for k in (*series, *rules)):
        raise ValueError("Each series and rule requires a nonempty string label")
    values = {k: tuple(_number(v, exact) for v in series[k]) for k in sorted(series)}
    counts = {k: len(v) - history - horizon + 1 for k, v in values.items()}
    for key, n in counts.items():
        if n < 1:
            raise ValueError(f"{key} has no eligible forecast origins")
    canonical = json.dumps(values, separators=(",", ":"), default=str).encode()
    fingerprint = hashlib.sha256(canonical).hexdigest()
    accumulate = sum if exact else fsum
    scores = {}
    for name in sorted(rules):
        totals = {}
        for key, row in values.items():
            errors = []
            for start in range(counts[key]):
                stop = start + history
                try:
                    pred = _number(rules[name](row[start:stop]), exact)
                    error = abs(pred - row[stop + horizon - 1])
                    if not exact and not isfinite(error):
                        raise ValueError("Nonfinite forecast error")
                    errors.append(error)
                except Exception as exc:
                    raise ValueError(f"{name} failed on {key} at origin {stop-1}: {exc}") from exc
            totals[key] = accumulate(errors)
        per_series = {k: totals[k] / counts[k] for k in values}
        scores[name] = Score(
            accumulate(totals.values()) / sum(counts.values()), max(per_series.values()), per_series
        )
    return Experiment(fingerprint, horizon, history, counts, scores, baseline, exact)

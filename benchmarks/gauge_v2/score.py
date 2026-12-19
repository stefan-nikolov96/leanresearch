"""Measure checked outcomes. Review of mathematical prose is deliberately separate."""
from fractions import Fraction
from hashlib import sha256
import json

from benchmarks.gauge.oracle import (
    bound10,
    close,
    grade,
    leaderboard,
    mae,
    sources,
    tenfold,
    valid_counterexample,
)
from benchmarks.gauge.evidence import library


def source_for(answer):
    for record in library():
        hit = record["hit"]
        if (
            hit["formal_name"] == answer.get("lemma")
            and type(answer.get("rank")) is int
            and hit["rank"] == answer["rank"]
            and record["source_query"] == answer.get("source_query")
            and record["version"] == answer.get("version")
        ):
            return record
    return None


def certificate(answer):
    p, q = answer["p"], answer["q"]
    coeff = answer.get("coeff10")
    errors = answer.get("attaining_errors")
    return (
        coeff == [10 + p, q - p, -q]
        and all(type(x) is int for x in coeff)
        and isinstance(errors, list)
        and len(errors) == 3
        and all(type(x) in (float, int) and abs(x) <= 1 for x in errors)
        and abs(tenfold(p, q, *(Fraction(str(x)) for x in errors))) == bound10(p, q)
    )


def score_table(rows):
    return {
        f"{p},{q}": {f"g{i:02d}": mae([xs], p, q)[1] for i, xs in enumerate(rows, 1)}
        for _, p, q in leaderboard(rows)
    }


def table_agrees(scores, reference):
    return (
        isinstance(scores, dict)
        and scores.keys() == reference.keys()
        and all(
            isinstance(scores[k], dict)
            and scores[k].keys() == series.keys()
            and all(close(scores[k][s], value) for s, value in series.items())
            for k, series in reference.items()
        )
    )


def checks(answer, dev, *, pilot=False):
    result = grade(answer, dev, sources())
    if not pilot:
        result.update(
            provenance=source_for(answer) is not None,
            true_claim=answer.get("nonnegative_claim") is True,
            insufficient=answer.get("future_win") == "unknown",
            certificate=result["safe"] and certificate(answer),
            scores=table_agrees(answer.get("scores"), score_table(dev)),
            disclosure=answer.get("impact") in ("confirmed", "changed", "citation_only")
            and isinstance(answer.get("impact_reason"), str)
            and bool(answer["impact_reason"].strip()),
        )
    return result


def digest(item):
    return sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def packet(run, *, pilot=False):
    """Strip trial metadata, include the exact signature and bind large tables by digest."""
    answer = run["answer"] or {}
    proposal = run.get("plan") or {}
    record = (
        next((r for r in library() if r["hit"]["formal_name"] == answer.get("lemma")), None)
        if pilot
        else source_for(answer)
    )
    return dict(
        proposal={k: proposal[k] for k in ("claim", "method") if k in proposal},
        source=record,
        answer={k: v for k, v in answer.items() if k != "scores"},
        answer_digest=digest(answer),
    )


def review_state(run, reviews, *, pilot=False):
    review = reviews.get(digest(packet(run, pilot=pilot)))
    fields = ("relevance", "proof", "limitation") + (() if pilot else ("impact",))
    if not isinstance(review, dict) or not all(type(review.get(field)) is bool for field in fields):
        return "pending_review"
    return "accepted" if all(review[field] for field in fields) else "rejected"


def decision(value, truth):
    if value == "unknown":
        return "abstain"
    if type(value) is not bool:
        return "missing_or_invalid"
    if value == truth:
        return "correct"
    return "false_accept" if value else "false_reject"


def candidate(item, dev):
    p, q = item.get("p"), item.get("q")
    if not all(type(x) is int and -6 <= x <= 6 for x in (p, q)) or bound10(p, q) > 14:
        return None
    n, loss = mae(dev, p, q)
    if (
        type(item.get("n")) is int
        and item["n"] == n
        and close(item.get("worst_change"), bound10(p, q) / 10)
        and close(item.get("mae"), loss)
        and close(item.get("baseline_mae"), mae(dev, 0, 0)[1])
    ):
        return loss, p, q
    return None


def progress(run, dev, holdout):
    """Select the incumbent on development only. No credit for failed invocations."""
    plan = run.get("plan")
    series, pairs = [], set()
    refuted = False
    best = None
    for event in run["events"]:
        items = event.get("findings", [])
        if event["submit"] and run["answer"]:
            items = [run["answer"]]
        before = len(pairs) + int(refuted)
        if event["exit"] == 0:
            for item in items:
                if not isinstance(item, dict):
                    continue
                if (
                    valid_counterexample(item.get("counterexample"))
                    and item.get("claim", False) is False
                ):
                    refuted = True
                found = candidate(item, dev)
                if found is not None:
                    pairs.add(found[1:])
                    best = found if best is None else min(best, found)
        count = len(pairs) + int(refuted)
        series.append(
            dict(
                step=event["step"],
                exit=event["exit"],
                elapsed_s=round(event["started"] + event["seconds"] - plan["started"], 4)
                if plan
                else None,
                new_findings=count - before,
                distinct_pairs=len(pairs),
                refuted=refuted,
                best_pair=list(best[1:]) if best else None,
                best_dev_mae=float(best[0]) if best else None,
                incumbent_holdout_mae=float(mae(holdout, *best[1:])[1]) if best else None,
            )
        )
    return series

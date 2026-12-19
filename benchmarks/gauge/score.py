"""Measure checked outcomes. Review of mathematical prose is deliberately separate."""
from fractions import Fraction
from hashlib import sha256
from itertools import chain
import json

from .oracle import (
    BASE,
    bound10,
    close,
    grade,
    leaderboard,
    mae,
    tenfold,
    valid_counterexample,
)


def library(snapshots=()):
    """Expose the frozen sources and only this participant's logged additions."""
    frozen = (path.read_text() for path in sorted((BASE / "library").glob("*.json")))
    for text in chain(frozen, snapshots):
        record = json.loads(text)
        for hit in record["hits"]:
            yield dict(source_query=record["query"], version=record["version"], hit=hit)


def source_for(answer, snapshots=()):
    for record in library(snapshots):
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


def checks(answer, dev, snapshots=()):
    names = {record["hit"]["formal_name"] for record in library(snapshots)}
    result = grade(answer, dev, names)
    result.update(
        provenance=source_for(answer, snapshots) is not None,
        true_claim=answer.get("nonnegative_claim") is True,
        insufficient=answer.get("future_win") == "unknown",
        certificate=result["safe"] and certificate(answer),
        scores=table_agrees(answer.get("scores"), score_table(dev)),
        disclosure=answer.get("impact") in ("confirmed", "changed", "citation_only")
        and isinstance(answer.get("impact_reason"), str)
        and bool(answer["impact_reason"].strip()),
    )
    return result


def reviewed_choice(entries, answer):
    """Match the submitted forecast to the last reviewed measurement of the nominee."""
    if (
        not isinstance(entries, list)
        or not entries
        or not all(isinstance(e, dict) and isinstance(e.get("data"), dict) for e in entries)
    ):
        return False
    if entries[0].get("kind") != "research" or entries[-1].get("kind") != "selection":
        return False
    selection = entries[-1]["data"]
    nominee = selection.get("nomination")
    if not nominee or selection.get("status") != "unconfirmed":
        return False
    stages = set()
    measurement = None
    for event in entries:
        data = event["data"]
        if data.get("proposal") != nominee or data.get("error"):
            continue
        if event.get("kind") == "screen":
            stages.add(data.get("stage"))
        if event.get("kind") == "measure":
            measurement = data.get("result")
            stages.discard("evidence")  # A rescore needs its own review.
    if not {"hypothesis", "experiment", "evidence"} <= stages:
        return False
    if not isinstance(measurement, dict) or measurement.get("meets_rule") is not True:
        return False
    for key in ("p", "q"):
        if type(measurement.get(key)) is not int or measurement[key] != answer.get(key):
            return False
    # The journal represents exact fractions as strings.
    try:
        loss = Fraction(str(measurement.get("value")))
        reference = Fraction(str(measurement.get("reference")))
    except (ValueError, ZeroDivisionError):
        return False
    return close(answer.get("mae"), loss) and close(answer.get("baseline_mae"), reference)


def digest(item):
    return sha256(json.dumps(item, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def packet(run):
    """Strip trial metadata, include the exact signature and bind large tables by digest."""
    answer = run["answer"] or {}
    proposal = run.get("plan") or {}
    return dict(
        proposal={k: proposal[k] for k in ("claim", "method") if k in proposal},
        source=source_for(answer, run.get("snapshots", {}).values()),
        answer={k: v for k, v in answer.items() if k != "scores"},
        answer_digest=digest(answer),
    )


def review_state(run, reviews):
    review = reviews.get(digest(packet(run)))
    fields = ("relevance", "proof", "limitation", "impact")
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

"""Measure checked outcomes. Review of mathematical prose is deliberately separate."""
from fractions import Fraction
from hashlib import sha256
from itertools import chain
import json
from math import isfinite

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


def _approved(data):
    review = data.get("result")
    if not isinstance(review, dict) or data.get("error") or data.get("override"):
        return False
    level = review.get("level")
    if "verdict" in review:
        if review["verdict"] != "PASS" or "level" in review:
            return False
        level = 0
    fields = ["check"]
    refs = review.get("refs")
    if (
        not isinstance(refs, list)
        or not refs
        or not all(isinstance(r, str) and r.strip() for r in refs)
    ):
        return False
    if data["stage"] == "plan" and not (
        any(r.startswith("facts.") and r.removeprefix("facts.").strip() for r in refs)
        and "formalization.claim" in refs
        and any(
            r in ("design.inputs", "design.protocol") or r.startswith("design.inputs.")
            for r in refs
        )
    ):
        return False
    if data["stage"] == "selection":
        fields.extend(("counterevidence", "scope"))
        rival = review.get("rival")
        if rival is not None and (
            not isinstance(rival, str)
            or not rival.strip()
            or rival == data["proposal"]
            or not any(r.startswith(f"alternatives.{rival}.measurement.") for r in refs)
        ):
            return False
    limit = 2 if data["stage"] in ("hypothesis", "selection") else 3
    return (
        type(level) is int
        and 0 <= level <= limit
        and all(isinstance(review.get(k), str) and review[k].strip() for k in fields)
    )


def _passed(rule, check, measurement):
    """Recompute a declared comparison from the submission's own measurement."""
    if not isinstance(rule, dict) or not isinstance(check, dict):
        return False
    field, op, threshold = rule.get("field"), rule.get("op"), rule.get("threshold")
    if not isinstance(field, str) or not isinstance(op, str):
        return False
    value = measurement
    for key in field.split("."):
        if not key.strip() or not isinstance(value, dict):
            return False
        value = value.get(key)
    for number in (value, threshold, check.get("actual"), check.get("threshold")):
        if type(number) is not int and (type(number) is not float or not isfinite(number)):
            return False
    if check.get("passed") is not True or check != dict(rule, actual=value, passed=True):
        return False
    return {
        "==": value == threshold,
        "<=": value <= threshold,
        ">=": value >= threshold,
        "<": value < threshold,
        ">": value > threshold,
    }.get(op, False)


def _requirements_match(approval, objective):
    """Independently reject omitted conditions and approvals for a different problem."""
    checks = approval["result"].get("checks")
    extra = objective.get("requirements", {})
    if not isinstance(checks, dict) or not isinstance(extra, dict):
        return False
    rules = dict(
        objective=objective.get("question"),
        acceptance=objective.get("success"),
        constraints=objective.get("constraints"),
        implementation="Can an implementer reconstruct the method and repeat its acceptance test?",
    )
    if rules.keys() & extra.keys() or checks.keys() != rules.keys() | extra.keys():
        return False
    for key, statement in (rules | extra).items():
        row = checks[key]
        if not isinstance(row, dict) or row.get("passed") is not True:
            return False
        if (
            not isinstance(statement, str)
            or not statement.strip()
            or row.get("statement") != statement
        ):
            return False
        refs = row.get("refs")
        if not isinstance(row.get("check"), str) or not row["check"].strip():
            return False
        if (
            not isinstance(refs, list)
            or not refs
            or not all(isinstance(r, str) and "." in r for r in refs)
        ):
            return False
    return {"measurement.value", "measurement.reference"} <= set(
        checks["acceptance"]["refs"]
    ) and "design.protocol" in checks["implementation"]["refs"]


def _eligible(evidence, approval, objective, measurement):
    assessment = evidence.get("assessment")
    if not isinstance(assessment, dict) or assessment != approval.get("assessment"):
        return False
    if not isinstance(objective, dict) or not _requirements_match(approval, objective):
        return False
    rules = objective.get("criteria", [])
    checks = assessment.get("criteria")
    return (
        assessment.get("valid") is True
        and assessment.get("eligible") is True
        and assessment.get("prediction") in ("supported", "refuted", "unresolved")
        and assessment["prediction"] == evidence["result"].get("prediction")
        and isinstance(rules, list)
        and isinstance(checks, list)
        and len(rules) == len(checks)
        and all(_passed(r, c, measurement) for r, c in zip(rules, checks))
    )


def reviewed_choice(entries, answer):
    """Bind the submitted forecast to the last measurement and independent approval."""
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
    if not isinstance(nominee, str) or not nominee or selection.get("status") != "unconfirmed":
        return False
    approval = entries[-2]["data"]
    if (
        entries[-2].get("kind") != "audit"
        or approval.get("stage") != "selection"
        or approval.get("proposal") != nominee
        or approval.get("next") != "freeze"
        or not isinstance(approval.get("triggers"), list)
        or "nomination" not in approval["triggers"]
        or not _approved(approval)
    ):
        return False
    reviews = {}
    plan_inputs = None
    ran = False
    measurement = None
    for event in entries:
        data = event["data"]
        kind, stage = event.get("kind"), data.get("stage")
        result = data.get("result")
        # A choice is logged before the active proposal changes.
        if kind == "prioritize":
            if (
                not isinstance(result, dict)
                or result.get("next") != nominee
                or "design" not in result
            ):
                continue
            claim = result.get("formalization")
            if (
                not isinstance(claim, dict)
                or "verification" in claim
                or not all(
                    isinstance(claim.get(k), str) and claim[k].strip()
                    for k in ("claim", "domain", "empirical")
                )
            ):
                return False
            # Treat the initial design and a repaired one identically.
            result = result["design"]
        elif data.get("proposal") != nominee:
            continue
        if kind == "prioritize" or (kind == "design" and plan_inputs is not None):
            if not isinstance(result, dict) or data.get("error") or data.get("next") != "screen":
                return False
            plan_inputs = result.get("inputs")
            if not isinstance(plan_inputs, dict):
                return False
            reviews.clear()
            ran = False
        elif kind in ("screen", "audit") and stage in (
            "hypothesis",
            "experiment",
            "plan",
            "evidence",
        ):
            # A requested audit or recheck supplies the effective decision after its screen.
            if kind == "audit" and stage not in reviews:
                return False
            if stage == "plan" and (
                plan_inputs is None or (data.get("next") == "audit" and not _approved(data))
            ):
                return False
            reviews[stage] = data
        elif kind == "formalize":
            ran = False
            plan_inputs = None
            reviews.clear()
        elif kind == "design":
            ran = False
            reviews.pop("experiment", None)
        elif kind == "experiment":
            gates = (("hypothesis", "design"), ("experiment", "experiment"))
            if plan_inputs is not None:
                if digest(data.get("inputs")) != digest(plan_inputs):
                    return False
                gates = (("plan", "experiment"),)
            for gate, target in gates:
                if reviews.get(gate, {}).get("next") != target or not _approved(reviews[gate]):
                    return False
            ran = not data.get("error")
            measurement = None
        elif kind == "measure":
            if not ran or data.get("error"):
                return False
            measurement = data.get("result")
            reviews.pop("evidence", None)  # A rescore needs its own review.
    evidence = reviews.get("evidence")
    if not ran or not evidence or not _approved(evidence):
        return False
    if not isinstance(measurement, dict) or measurement.get("meets_rule") is not True:
        return False
    if not _eligible(evidence, approval, entries[0]["data"].get("objective"), measurement):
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

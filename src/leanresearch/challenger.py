"""Decide when another reviewer is needed and what evidence they can inspect."""

from collections import Counter
from hashlib import sha256
import json

from .dossier import require, visible_comments
from .requirements import objective_for


_TRIGGERS = {
    "new_family",
    "methodology",
    "transformation",
    "control",
    "measurement",
    "direction",
    "isolation",
    "extrapolation",
}
_MATERIAL = {
    "hypothesis": ("formalization",),
    "experiment": ("design",),
    "plan": ("formalization", "design"),
    "evidence": ("measurement",),
}


def _declared(record):
    reasons = record.get("review_triggers", [])
    require(
        isinstance(reasons, list) and all(isinstance(r, str) and r in _TRIGGERS for r in reasons),
        "Unknown review trigger",
    )
    return set(reasons)


def _check_separation(value):
    """Catch structured review records, including JSON comment headers in source.

    Reject the submission rather than changing the code seen by either reviewer.
    Hosts must also keep free-text coaching and shared conversation history out.
    """
    if isinstance(value, dict):
        require(
            "verdict" not in value
            and not ("level" in value and {"refs", "concern", "check"} & value.keys()),
            "Keep reviewer verdicts separate from research inputs",
        )
        for item in value.values():
            _check_separation(item)
    elif isinstance(value, list):
        for item in value:
            _check_separation(item)
    elif isinstance(value, str) and ('"verdict"' in value or '"level"' in value):
        for line in value.splitlines():
            header = line.lstrip(" #/\t")
            if header.startswith("{"):
                try:
                    record = json.loads(header)
                except ValueError:
                    continue
                _check_separation(record)


def validate_submission(record):
    _declared(record)
    _check_separation(record)


def _material_triggers(stage, work):
    return {reason for key in _MATERIAL.get(stage, ()) for reason in _declared(work[key])}


def focus(state, screen_triggers):
    """Put decision risks in existing reviews, without adding routine calls."""
    stage = state["stage"]
    work = state["dossiers"][state["active"]]
    triggers = set(screen_triggers) | _material_triggers(stage, work)
    if stage == "experiment" and not triggers.intersection({"measurement", "direction"}):
        return {}
    previous = {
        k: d
        for k, d in state["dossiers"].items()
        if k != state["active"] and d["status"] == "completed"
    }
    family = work["formalization"].get("family")
    same = [k for k, d in previous.items() if family and d["formalization"].get("family") == family]
    metric, direction, ties = [], [], []
    empirical = objective_for(state).get("evidence", "empirical") == "empirical"
    if stage in ("hypothesis", "plan") and not previous:
        metric.append("initial")
    if stage in ("selection", "handoff"):
        metric.append("stopping")
        direction.append("stopping")
    if empirical and stage in ("evidence", "selection"):
        value = work["measurement"]["value"]
        bound = objective_for(state).get("metric_bound")
        if bound is not None and value == bound:
            metric.append("saturated")
        ties = [k for k, d in previous.items() if d["measurement"]["value"] == value]
        if ties:
            metric.append("tie")
    if same and stage != "experiment":
        direction.append("repeated_family")
    if "measurement" in triggers:
        metric.append("measurement")
    if "direction" in triggers:
        direction.append("direction")

    questions = {}
    if empirical and metric:
        questions["metric"] = dict(reasons=metric, case=state.get("metric_case"), ties=ties)
    if direction:
        # Routine reviews only need the shortlist. At a decision to stop or
        # an explicit direction challenge, inspect parked alternatives too.
        pool = state["hypotheses"]
        names = pool if "stopping" in direction or "direction" in triggers else state["shortlist"]
        untested = {
            k: pool[k]["mechanism"] for k in names if pool[k]["status"] in ("available", "parked")
        }
        untested.update(
            {
                k: d["proposal"]["idea"]
                for k, d in state["dossiers"].items()
                if d["status"] == "queued"
            }
        )
        questions["direction"] = dict(reasons=direction, same_family=same, untested=untested)
    return questions


def triggers(state, view, screen, run_id, step):
    """Sample routine advances deterministically so recovery preserves the draw."""
    stage = view["stage"]
    reasons = _material_triggers(stage, view) | _declared(screen)
    if stage in state["pending_audits"]:
        reasons.add("recheck")
    if (
        stage in ("hypothesis", "plan")
        and "family" in view["formalization"]
        and view["formalization"]["family"] not in state["reviewed_families"]
    ):
        reasons.add("new_family")
    if (
        stage in ("experiment", "plan")
        and view["design"]["control"] != view["objective"]["baseline"]
    ):
        reasons.add("control")
    if reasons:
        return sorted(reasons)
    draw = int.from_bytes(sha256(f"{run_id}/{step}".encode()).digest()[:8], "big")
    return ["sample"] if draw < state["spec"]["audit_rate"] * 2**64 else []


def alternatives(state):
    """Expose the full comparison set without letting the nominator pick a weak rival."""
    return {
        name: dict(
            proposal=d["proposal"],
            measurement=d["measurement"],
            assessment=d["assessment"],
            comments=visible_comments(d),
            diagnostics=d["diagnostics"],
        )
        for name, d in state["dossiers"].items()
        if name != state["active"] and d["status"] == "completed"
    }


def audit_summary(entries):
    """Derive cost and interventions from committed calls, including recovered ones."""
    audits = [e["data"] for e in entries if e["kind"] == "audit"]
    reasons = Counter(r for a in audits for r in a["triggers"])
    changed = 0
    for data in audits:
        step = data["screen_step"]
        if step and data["stage"] == "evidence" and data.get("assessment", {}).get("valid"):
            first = entries[step]["data"]["result"]
            changed += first["prediction"] != data["assessment"]["prediction"]
    return dict(
        calls=len(audits),
        elapsed_ms=sum(
            a["elapsed_ms"] + sum(t["elapsed_ms"] for t in a.get("invalid_attempts", []))
            for a in audits
        ),
        by_trigger=dict(reasons),
        challenges=sum(
            a["next"] == "argue" or (a["stage"] == "handoff" and a["next"] == "prioritize")
            for a in audits
        ),
        changed_predictions=changed,
    )

"""Decide when another reviewer is needed and what evidence they can inspect."""

from collections import Counter
from hashlib import sha256
import json

from .dossier import fields, require, visible_comments


_TRIGGERS = {
    "new_family",
    "methodology",
    "transformation",
    "control",
    "measurement",
    "isolation",
    "extrapolation",
}
_MATERIAL = {"hypothesis": "formalization", "experiment": "design", "evidence": "measurement"}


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


def triggers(state, view, screen, run_id, step):
    """Sample routine advances deterministically so recovery preserves the draw."""
    stage = view["stage"]
    material = view[_MATERIAL[stage]]
    reasons = _declared(material) | _declared(screen)
    if stage in state["pending_audits"]:
        reasons.add("recheck")
    if stage == "hypothesis" and "family" in material:
        fields(material, "family")
        if material["family"] not in state["reviewed_families"]:
            reasons.add("new_family")
    if stage == "experiment" and material["control"] != view["objective"]["baseline"]:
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
        elapsed_ms=sum(a["elapsed_ms"] for a in audits),
        by_trigger=dict(reasons),
        challenges=sum(a["next"] == "argue" for a in audits),
        changed_predictions=changed,
    )

"""Translate a problem once and derive the handoff from the confirmed dossier."""

from copy import deepcopy

from .criteria import finite_number, validate_criteria
from .dossier import fields, measurement_step, require
from .journal import _evidence_json


_RULES = ("metric", "baseline", "criteria", "metric_bound")


def _pick(record, *keys):
    return {k: record[k] for k in keys if k in record}


def _validate_rules(row):
    if "metric_bound" in row:
        require(finite_number(row["metric_bound"]), "Supply a finite numeric metric_bound")
    validate_criteria(row.get("criteria", []))


def validate_problem(row, *, runnable=False):
    """Descriptive problems can group earlier investigations without a shared metric."""
    require(isinstance(row, dict), "Supply a problem")
    required = ("objective", "constraints", "acceptance")
    fields(row, *required)
    require(row.keys() <= {*required, *_RULES}, "Unexpected problem fields")
    if runnable or row.keys() & set(_RULES):
        fields(row, "metric", "baseline")
    _validate_rules(row)
    return row


def study_objective(problem, objective):
    """Keep the original objective as the only actor and checkpoint representation."""
    require((problem is None) != (objective is None), "Supply either problem or objective")
    if problem is None:
        require(isinstance(objective, dict), "Supply the objective")
        fields(objective, "question", "metric", "baseline", "success", "constraints")
        _validate_rules(objective)
        return objective
    validate_problem(problem, runnable=True)
    return dict(
        question=problem["objective"],
        success=problem["acceptance"],
        **_pick(problem, "constraints", *_RULES),
    )


def _source(run_id, state, entries):
    name = state["nomination"]
    dossier = state["dossiers"][name]
    last = state["callbacks"]
    # A completed checkpoint can be reopened without executing the decision nodes.
    # Require the matching journal before presenting its claims to an implementer.
    tail = entries[last:]
    require(
        [e["kind"] for e in tail] == ["audit", "selection", "confirmation"],
        "Missing selection audit or confirmation",
    )
    audit, selection, confirmation = (e["data"] for e in tail)
    review = dossier["selection_review"]
    require(
        all(isinstance(e["data"], dict) for e in tail)
        and entries[0]["kind"] == "research"
        and entries[0]["data"] == state["spec"]
        and audit.get("step") == last
        and audit.get("stage") == "selection"
        and audit.get("proposal") == name
        and audit.get("next") == "freeze"
        and audit.get("error") is None
        and _evidence_json(audit.get("result")) == _evidence_json(review)
        and _evidence_json(audit.get("assessment")) == _evidence_json(dossier["assessment"])
        and selection == dict(nomination=name, reason=state["reason"], status="unconfirmed")
        and confirmation.get("accept") is True,
        "Incompatible nomination or confirmation",
    )
    source = dict(
        run_id=run_id,
        experiment_step=dossier["experiment_step"],
        measure_step=measurement_step(dossier, entries),
        audit_step=last,
        confirmation_step=last + 2,
    )
    if "verification" in dossier:
        step = next(
            (i for i in reversed(dossier["steps"]) if entries[i]["kind"] == "verification"), None
        )
        data = entries[step]["data"] if step else {}
        require(
            step
            and step < source["experiment_step"]
            and data.get("step") == step
            and data.get("proposal") == name
            and data.get("error") is None
            and data.get("inputs") == dossier["formalization"]["verification"]
            and data.get("result") == dossier["verification"],
            "Missing or incompatible verification",
        )
        source["verification_step"] = step
    return source


def proposal(run_id, state, entries):
    """Derive a handoff only from a confirmed recommendation. Keep private results out."""
    if state["status"] != "recommended":
        return None
    source = _source(run_id, state, entries)
    name = state["nomination"]
    dossier = state["dossiers"][name]
    review = dossier["selection_review"]
    objective = state["spec"]["objective"]
    idea = dossier["proposal"]
    qualified = [
        dict(
            step=c["id"],
            concern=c["concern"],
            **_pick(c, "claim"),
            **_pick(c.get("answer", {}), "reason"),
        )
        for c in dossier["comments"]
        if c["status"] == "qualified"
    ]
    return deepcopy(
        dict(
            problem=dict(
                objective=objective["question"],
                acceptance=objective["success"],
                **_pick(objective, "constraints", *_RULES),
            ),
            candidate=name,
            approach=idea["idea"],
            representation=_pick(
                dossier["formalization"], "claim", "domain", "family", "empirical"
            ),
            verification=_pick(dossier["verification"], "status", "mode")
            if "verification" in dossier
            else None,
            implementation=_pick(dossier["design"], "control", "protocol", "inputs"),
            prediction=idea["prediction"],
            falsifier=idea["falsifier"],
            validation=dict(
                **_pick(dossier["measurement"], "value", "reference", "meets_rule"),
                **_pick(dossier["assessment"], "prediction", "criteria"),
                check=dossier["evidence"]["check"],
            ),
            comparison=_pick(review, "check", "rival"),
            limitations=dict(
                scope=review["scope"],
                counterevidence=review["counterevidence"],
                qualifications=qualified,
            ),
            source=source,
        )
    )

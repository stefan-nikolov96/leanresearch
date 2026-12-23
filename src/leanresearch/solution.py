"""Project reviewed development leads and separately confirmed solutions from evidence."""

from copy import deepcopy
from pathlib import PurePosixPath
import re

from . import framing, hypotheses, protocol
from .dossier import measurement_step, require, result_digest, verification_step
from .journal import _evidence_json
from .requirements import (
    OPTIONAL_PROBLEM_FIELDS,
    direct_measurement,
    objective_for,
    requirements,
    validate_selection,
    verification_error,
)


def _pick(record, *keys):
    return {k: record[k] for k in keys if k in record}


def _check_citations(state, dossier, entries):
    proposal = dossier["proposal"]
    citations = hypotheses.citations(state, proposal)
    if not citations:
        return
    # A pooled idea can acquire citations in multiple replies before promotion,
    # including via a matching idea from the other discovery path.
    if "citation" not in proposal:
        names = {c["hypothesis"] for c in citations}
        start, promoted = dossier["steps"][:2]
        recorded = []
        aliases = names - {proposal["id"]}
        for entry in entries[start:promoted]:
            if entry["kind"] != "discover":
                continue
            reply = entry["data"].get("result")
            require(isinstance(reply, dict), "Missing citation response")
            if aliases:
                for item in reply.get("hypotheses", []):
                    if item.get("id") in aliases and hypotheses.same_claim(item, proposal):
                        aliases.remove(item["id"])
            recorded.extend(c for c in reply.get("citations", []) if c.get("hypothesis") in names)
        require(not aliases, "Incompatible citation transfer")
        require(_evidence_json(recorded) == _evidence_json(citations), "Incompatible citation")
    protocol.proposal_leads(state, proposal, entries)


def check_decisions(state, dossier, entries):
    """Match the selected idea, effective plan and last evidence review after repairs."""
    name = dossier["proposal"]["id"]
    fields = ("idea", "prediction", "falsifier", "observation", "citation")
    plan = {}
    evidence = {}
    proposal = {}
    diagnostics = {}
    for step in dossier["steps"]:
        event = entries[step]
        kind, data = event["kind"], event["data"]
        result = data.get("result")
        if kind in ("independent", "discover", "prioritize", "formalize", "design"):
            require(
                isinstance(result, dict) and data.get("step") == step and not data.get("error"),
                "Missing or incompatible proposal or plan",
            )
        if kind in ("independent", "discover"):
            for item in result.get("proposals", result.get("hypotheses", [])):
                if item["id"] == name:
                    proposal = _pick(item, *fields)
                    if "hypotheses" in result:
                        proposal.pop("falsifier", None)
                        proposal["idea"] = item["mechanism"]
        elif kind == "prioritize" and result.get("next") == name:
            plan.update(_pick(result, "formalization", "design"))
            if "falsifier" not in proposal:
                proposal.update(_pick(result, "falsifier"))
        elif kind in ("formalize", "design"):
            require(data.get("proposal") == name, "Incompatible plan")
            field = "formalization" if kind == "formalize" else "design"
            plan[field] = result
        elif kind in ("measure", "verification"):
            # A repair can repeat a diagnostic for the same open comment.
            diagnostics.clear()
        elif kind == "diagnostic" and type(data.get("comment_id")) is int:
            diagnostics[str(data["comment_id"])] = (step, data)
        elif kind in ("screen", "audit") and data.get("stage") == "evidence":
            evidence = data
    require(
        _evidence_json(proposal) == _evidence_json(_pick(dossier["proposal"], *fields))
        and _evidence_json(plan) == _evidence_json(_pick(dossier, "formalization", "design")),
        "Missing or incompatible proposal, formalization or design",
    )
    require(
        evidence.get("proposal") == name
        and evidence.get("error") is None
        and _evidence_json(evidence.get("assessment")) == _evidence_json(dossier["assessment"])
        and result_digest(evidence.get("result")) == dossier.get("evidence_digest")
        and _pick(evidence["result"], "check", "refs") == dossier["evidence"],
        "Missing or incompatible evidence review",
    )
    _check_citations(state, dossier, entries)
    _check_diagnostics(dossier, diagnostics, entries)


def _check_diagnostics(dossier, diagnostics, entries):
    """Bind the latest result to the original request, including after a retry."""
    name = dossier["proposal"]["id"]
    fields = ("level", "claim", "concern", "refs", "check", "diagnostic")
    completed = {
        str(c["id"]): c for c in dossier["comments"] if c.get("diagnostic_status") == "completed"
    }
    require(completed.keys() == dossier["diagnostics"].keys(), "Missing diagnostic evidence")
    for key, note in completed.items():
        event = entries[note["id"]]
        request = event["data"]
        require(
            event["kind"] in ("screen", "audit")
            and request.get("step") == note["id"]
            and request.get("proposal") == name
            and request.get("stage") == note["stage"]
            and request.get("error") is None
            and isinstance(request.get("result"), dict)
            and _evidence_json(_pick(request["result"], *fields))
            == _evidence_json(_pick(note, *fields)),
            "Missing or incompatible diagnostic request",
        )
        step, data = diagnostics.get(key, (None, {}))
        result = data.get("result")
        require(
            step
            and data.get("step") == step
            and data.get("proposal") == name
            and data.get("stage") == note["stage"]
            and data.get("error") is None
            and isinstance(result, dict)
            and _evidence_json({k: v for k, v in result.items() if k != "opportunities"})
            == _evidence_json(dossier["diagnostics"][key]),
            "Missing or incompatible diagnostic",
        )


def checked_steps(state, entries):
    """Resolve the same reviewed evidence before confirmation and on later export."""
    name = state["nomination"]
    dossier = state["dossiers"][name]
    last = state["callbacks"]
    require(
        len(entries) >= last + 2
        and entries[last]["kind"] == "audit"
        and entries[last + 1]["kind"] == "selection",
        "Missing selection audit",
    )
    audit, selection = (e["data"] for e in entries[last : last + 2])
    review = dossier["selection_review"]
    require(
        isinstance(audit, dict)
        and entries[0]["kind"] == "research"
        and _evidence_json(entries[0]["data"]) == _evidence_json(state["spec"])
        and audit.get("step") == last
        and audit.get("stage") == "selection"
        and audit.get("proposal") == name
        and audit.get("next") == "freeze"
        and audit.get("error") is None
        and _evidence_json(audit.get("result")) == _evidence_json(review)
        and _evidence_json(audit.get("assessment")) == _evidence_json(dossier["assessment"])
        and selection == dict(nomination=name, reason=state["reason"], status="unconfirmed")
        and dossier["assessment"]["eligible"] is True,
        "Incompatible nomination or audit",
    )
    if "prompt" in state["spec"]:
        framing.check_record(state, entries)
    check_decisions(state, dossier, entries)
    source = dict(audit_step=last, confirmation_step=last + 2)
    objective = objective_for(state)
    kind = objective.get("evidence", "empirical")
    view = dict(
        dossier, objective=objective, requirements=requirements(objective), facts=state["facts"]
    )
    if kind == "empirical":
        require("result_digest" in dossier, "Missing experiment fingerprint")
        source.update(
            experiment_step=dossier["experiment_step"],
            measure_step=measurement_step(dossier, entries),
        )
        view["result"] = entries[source["experiment_step"]]["data"]["result"]
    else:
        verified = direct_measurement(dossier["verification"])
        require(
            dossier["assessment"]["prediction"] == "supported"
            and _evidence_json(verified) == _evidence_json(dossier["measurement"]),
            "Unsupported result",
        )
    if kind != "empirical" or "verification" in dossier:
        step = verification_step(dossier, entries)
        require(
            step < source.get("experiment_step", last)
            and not verification_error(dossier["formalization"], dossier["verification"], kind),
            "Missing or incompatible verification",
        )
        source["verification_step"] = step
    validate_selection(view, review)
    return source


def _implementation(dossier, source, entries):
    if "experiment_step" in source:
        implementation = _pick(dossier["design"], "control", "protocol", "inputs", "replay")
        step = source["experiment_step"]
    else:
        model = dossier["formalization"]
        implementation = dict(inputs=model["verification"], replay=model["replay"])
        step = source["verification_step"]
    if artifact := _artifact(entries[step]):
        implementation["artifact"] = artifact
    if "experiment_step" in source and "verification_step" in source:
        if artifact := _artifact(entries[source["verification_step"]]):
            implementation["verification_artifact"] = artifact
    return implementation


def _artifact(entry):
    """Preserve only a portable reference supplied by the tested tool. Never open it."""
    artifact = entry["data"]["result"].get("artifact")
    if not isinstance(artifact, dict):
        return None
    path = artifact.get("path")
    digest = artifact.get("sha256")
    if (
        isinstance(path, str)
        and path.strip()
        and path != "."
        and not path.startswith("/")
        and all(c not in path for c in (":", "\\", "\x00"))
        and ".." not in PurePosixPath(path).parts
        and isinstance(digest, str)
        and re.fullmatch("[0-9a-f]{64}", digest)
    ):
        return dict(path=path, sha256=digest)
    return None


def _problem(state):
    objective = objective_for(state)
    return dict(
        objective=objective["question"],
        acceptance=objective["success"],
        **_pick(objective, "constraints", *OPTIONAL_PROBLEM_FIELDS),
    )


def _representation(state, dossier):
    result = _pick(
        dossier["formalization"], "claim", "domain", "family", "empirical", "model", "assumptions"
    )
    citations = hypotheses.citations(state, dossier["proposal"])
    if citations:
        result["citations"] = [_pick(c, "step", "rank", "assumptions") for c in citations]
    return result


def _direction(state, row, entries):
    dossier = state["dossiers"][row["id"]]
    require(
        dossier["status"] == "completed"
        and dossier["assessment"]["valid"] is True
        and "result_digest" in dossier,
        "Missing reviewed experiment",
    )
    check_decisions(state, dossier, entries)
    source = dict(
        experiment_step=dossier["experiment_step"],
        measure_step=measurement_step(dossier, entries),
    )
    if "verification" in dossier:
        source["verification_step"] = verification_step(dossier, entries)
    idea = dossier["proposal"]
    return dict(
        **row,
        approach=idea["idea"],
        prediction=idea["prediction"],
        falsifier=idea["falsifier"],
        representation=_representation(state, dossier),
        implementation=_implementation(dossier, source, entries),
        assessment=dossier["assessment"],
        measurement=_pick(
            dossier["measurement"], "metric", "baseline", "value", "reference", "meets_rule"
        ),
        evidence=dossier["evidence"]["check"],
        concerns=[
            _pick(c, "stage", "claim", "concern", "impact")
            for c in dossier["comments"]
            if c["status"] in ("advisory", "unresolved", "qualified")
        ],
        source=source,
    )


def research_handoff(run_id, state, entries):
    """Rebuild the development packet only after its independent audit and freeze."""
    if state["status"] != "handoff":
        return None
    step = state["callbacks"]
    require(
        protocol.research_only(state)
        and not state["nomination"]
        and len(entries) == step + 2
        and entries[0]["kind"] == "research"
        and entries[0]["data"] == state["spec"]
        and [row["kind"] for row in entries[-3:]] == ["prioritize", "audit", "selection"],
        "Missing research handoff evidence",
    )
    choice, audit, frozen = (row["data"] for row in entries[-3:])
    request = choice.get("result")
    require(
        isinstance(request, dict)
        and request.get("next") == "finish"
        and choice.get("step") == step - 1
        and choice.get("next") == "audit"
        and not choice.get("error")
        and request.get("reason") == state["reason"]
        and request.get("directions") == state["directions"]
        and audit.get("stage") == "handoff"
        and audit.get("step") == step
        and audit.get("proposal") == state["directions"][0]["id"]
        and not audit.get("error")
        and audit.get("next") == "freeze"
        and _evidence_json(audit.get("result")) == _evidence_json(state["handoff_review"])
        and frozen == dict(nomination=None, reason=state["reason"], status="handoff"),
        "Incompatible research handoff or audit",
    )
    if "prompt" in state["spec"]:
        framing.check_record(state, entries)
    return deepcopy(
        dict(
            problem=_problem(state),
            reason=state["reason"],
            directions=[_direction(state, row, entries) for row in state["directions"]],
            review=_pick(state["handoff_review"], "check", "concern", "claim"),
            source=dict(run_id=run_id, audit_step=step),
        )
    )


def proposal(run_id, state, entries):
    """Derive a handoff only from a confirmed recommendation. Keep private results out."""
    if state["status"] != "recommended":
        return None
    name = state["nomination"]
    dossier = state["dossiers"][name]
    review = dossier["selection_review"]
    # Historical runs without these checks are still readable as evidence.
    if "checks" not in review:
        return None
    source = dict(run_id=run_id, **checked_steps(state, entries))
    require(
        len(entries) == source["confirmation_step"] + 1
        and entries[-1]["kind"] == "confirmation"
        and isinstance(entries[-1]["data"], dict)
        and entries[-1]["data"].get("accept") is True,
        "Missing or incompatible confirmation",
    )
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
            problem=_problem(state),
            candidate=name,
            approach=idea["idea"],
            representation=_representation(state, dossier),
            verification=_pick(dossier["verification"], "status", "mode", "checked")
            if "verification" in dossier
            else None,
            implementation=_implementation(dossier, source, entries),
            checks={k: _pick(v, "check", "refs") for k, v in review["checks"].items()},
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

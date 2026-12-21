"""Which evidence can satisfy a research problem and support implementation."""

from .criteria import finite_number, validate_criteria
from .dossier import _text, fields, require, validate_refs


OPTIONAL_PROBLEM_FIELDS = (
    "metric",
    "baseline",
    "criteria",
    "metric_bound",
    "evidence",
    "requirements",
)
_IMPLEMENTATION = "Can an implementer reconstruct the method and repeat its acceptance test?"


def requirements(objective):
    """The selection auditor answers each condition in the same decision."""
    return dict(
        objective=objective["question"],
        acceptance=objective["success"],
        constraints=objective["constraints"],
        implementation=_IMPLEMENTATION,
        **objective.get("requirements", {}),
    )


def _validate_rules(row, runnable):
    kind = row.get("evidence", "empirical")
    require(kind in ("empirical", "proof", "computation"), "Unknown evidence kind")
    extra = row.get("requirements", {})
    require(
        isinstance(extra, dict)
        and all(
            _text(k)
            and "." not in k
            and k not in ("objective", "acceptance", "constraints", "implementation")
            and _text(v)
            for k, v in extra.items()
        ),
        "Supply distinct named requirements",
    )
    criteria = row.get("criteria", [])
    validate_criteria(criteria)
    if kind == "empirical":
        if runnable or row.keys() & {"metric", "baseline", "criteria", "metric_bound", "evidence"}:
            fields(row, "metric", "baseline")
        if "metric_bound" in row:
            require(finite_number(row["metric_bound"]), "Supply a finite numeric metric_bound")
    else:
        require(
            not row.keys() & {"metric", "baseline", "metric_bound"},
            "Only empirical evidence uses metrics and baselines",
        )
        require(
            not criteria
            or (kind == "computation" and all(c["field"] == "value" for c in criteria)),
            "Only computed values support numeric criteria on direct evidence",
        )


def validate_problem(row, *, runnable=False):
    """Descriptive problems can group earlier investigations without a shared metric."""
    require(isinstance(row, dict), "Supply a problem")
    required = ("objective", "constraints", "acceptance")
    fields(row, *required)
    require(row.keys() <= {*required, *OPTIONAL_PROBLEM_FIELDS}, "Unexpected problem fields")
    _validate_rules(row, runnable)
    return row


def objective_for(state):
    """The resolved question can differ from the immutable request."""
    return state["objective"] if "prompt" in state["spec"] else state["spec"]["objective"]


def required_tools(objective):
    if objective.get("evidence", "empirical") == "empirical":
        return {"experiment", "measure"}
    return {"verification"}


def study_objective(problem, objective):
    """Keep the original objective as the only actor and checkpoint representation."""
    require((problem is None) != (objective is None), "Supply either problem or objective")
    if problem is None:
        require(isinstance(objective, dict), "Supply the objective")
        fields(objective, "question", "success", "constraints")
        _validate_rules(objective, True)
        return objective
    validate_problem(problem, runnable=True)
    return dict(
        question=problem["objective"],
        success=problem["acceptance"],
        **{k: problem[k] for k in ("constraints", *OPTIONAL_PROBLEM_FIELDS) if k in problem},
    )


def matches_claim(formalization, result):
    """Compare only the assertion identified by the trusted adapter."""
    return result.get("checked") == {key: formalization[key] for key in ("claim", "domain")}


def direct_measurement(verification):
    score = {key: verification[key] for key in ("checked", "status")}
    if verification["mode"] == "compute":
        score["value"] = verification["value"]
    return score


def verification_error(formalization, result, evidence):
    """Distinguish a missing check from a negative answer to the right question."""
    if not matches_claim(formalization, result):
        return "The verifier must check the exact formalized claim and domain"
    if result.get("status") not in ("proved", "feasible", "checked"):
        return f"Required verification returned {result.get('status')}"
    mode = result.get("mode")
    status = result.get("status")
    if evidence == "computation":
        value = result.get("value")
        if mode != "compute" or status != "checked" or not (finite_number(value) or _text(value)):
            return "A computation needs a checked result and a finite number or text value"
    elif evidence == "empirical" and mode == "exists" and status == "feasible":
        return None
    elif mode != "prove" or status != "proved":
        return "The verification did not prove the required claim"
    return None


def _check_qualifications(rules, comments):
    mandatory = {value.strip().casefold() for value in (*rules.keys(), *rules.values())}
    mandatory.update(
        (
            "objective.question",
            "objective.success",
            "objective.constraints",
            "problem.objective",
            "problem.acceptance",
            "problem.constraints",
        )
    )
    for prefix in ("requirements.", "objective.requirements.", "problem.requirements."):
        mandatory.update(prefix + name.casefold() for name in rules)
    for comment in comments:
        if comment["status"] == "qualified":
            claim = comment.get("claim")
            require(
                not isinstance(claim, str) or claim.strip().casefold() not in mandatory,
                "Cannot qualify a mandatory requirement",
            )


def validate_selection(view, response):
    """A positive selection needs a cited finding for each condition."""
    rules = view["requirements"]
    checks = response.get("checks")
    require(
        isinstance(checks, dict) and checks.keys() == rules.keys(),
        "Assess the objective, acceptance, constraints, implementation and all named requirements",
    )
    _check_qualifications(rules, view.get("comments", []))
    evidence = {"verification", "result", "measurement", "design", "diagnostics", "facts"}
    kind = view["objective"].get("evidence", "empirical")
    for key, statement in rules.items():
        finding = checks[key]
        require(
            isinstance(finding, dict)
            and finding.keys() == {"statement", "check", "refs", "passed"}
            and finding["passed"] is True
            and finding["statement"] == statement,
            f"Check the original {key} requirement",
        )
        fields(finding, "check")
        text = finding["check"].strip()
        require(
            text != statement.strip() and text.casefold() not in ("pass", "ok", "approved", "yes"),
            f"Explain the evidence for {key}",
        )
        refs = finding["refs"]
        validate_refs(view, refs)
        sources = {r.partition(".")[0] for r in refs}
        require(
            sources <= evidence | {"formalization", "proposal"} and all("." in r for r in refs),
            f"Cite evidence for {key}",
        )
        if key == "acceptance":
            needed = {
                "proof": {"verification.status"},
                "computation": {"verification.value"},
                "empirical": {"measurement.value", "measurement.reference"},
            }[kind]
            require(needed.issubset(refs), "Cite the result used to accept the candidate")
        elif key == "implementation":
            if kind == "empirical":
                require(
                    "design.protocol" in refs
                    and any(
                        r in ("proposal.idea", "formalization.model", "design.inputs")
                        or r.startswith("design.inputs.")
                        for r in refs
                    ),
                    "Cite the tested method and protocol",
                )
            else:
                fields(view["formalization"], "model", "replay")
                require(
                    {"formalization.model", "formalization.replay"}.issubset(refs),
                    "Cite the model and replay instructions",
                )
        else:
            require(sources & evidence, f"Substantiate {key} independently of the claim")

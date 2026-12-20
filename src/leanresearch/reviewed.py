"""Agent-directed research with proposal dossiers, selective review and a sealed decision."""

from __future__ import annotations

from copy import deepcopy
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from time import perf_counter
from typing import Callable, Literal, Mapping

from . import challenger, discovery, hypotheses, opportunities
from .criteria import evaluate_criteria, finite_number, validate_criteria
from .dossier import (
    acknowledge,
    answer_concerns,
    assessment,
    comment,
    fields as _fields,
    new_dossier,
    pass_references,
    pending_diagnostics,
    repair,
    require as _require,
    review_level,
    summary,
    unresolved,
    validate_pass,
    visible_comments,
)
from .graph import _add_decision, _attempt, _drive, _langgraph, _text
from .journal import Journal, _evidence_json


_PHASES = (
    "reconnaissance",
    "discover",
    "search",
    "prioritize",
    "formalize",
    "verification",
    "screen",
    "audit",
    "argue",
    "pilot",
    "design",
    "experiment",
    "measure",
    "diagnostic",
)
_AFTER_PASS = {"hypothesis": "design", "experiment": "experiment", "plan": "experiment"}


def _identifier(name):
    return _text(name) and "." not in name


def _active(state):
    return state["dossiers"][state["active"]]


def _index(state):
    """Expose the queue and outcomes without maintaining duplicate mutable records."""
    index = dict(queue=[], completed={}, rejected={}, deferred={})
    for name, dossier in state["dossiers"].items():
        status = dossier["status"]
        if status == "queued":
            index["queue"].append(dossier["proposal"])
        elif status == "completed":
            index["completed"][name] = dossier["measurement"]
        elif status in ("deferred", "rejected"):
            index[status][name] = dossier["decision"]
    return index


def _screen(state, stage):
    state.update(phase="screen", stage=stage)
    if stage == "selection":
        state.update(phase="audit", triggers=["nomination"])
    _active(state).pop("pilot", None)
    _active(state).pop("concern", None)


def _withdraw(state):
    """A reopened score can no longer motivate another proposal or win selection."""
    invalid = ["result_" + state["active"]]
    while invalid:
        fact = invalid.pop()
        opportunities.withdraw(state, fact)
        hypotheses.withdraw(state, fact)
        if fact not in state["facts"]:
            continue
        del state["facts"][fact]
        for name, dossier in state["dossiers"].items():
            if dossier["proposal"]["observation"] != fact:
                continue
            if dossier["status"] in ("queued", "completed"):
                dossier.update(status="deferred", decision=f"Withdrawn observation {fact}")
                dossier["assessment"]["eligible"] = False
                invalid.append("result_" + name)


def _close(state, outcome, evidence):
    dossier = _active(state)
    if outcome == "completed":
        state["facts"]["result_" + state["active"]] = evidence
    else:
        _withdraw(state)
        dossier["assessment"]["eligible"] = False
        dossier["decision"] = evidence
    for note in unresolved(dossier):
        if note.get("diagnostic_status") == "pending":
            note["diagnostic_status"] = "skipped"
    dossier["status"] = outcome
    state.pop("recheck", None)
    state.pop("blind_step", None)
    state.pop("triggers", None)
    state["pending_audits"] = []
    state.update(active=None, stage=None, phase="prioritize")


def _freeze(state, name, reason):
    state.update(
        phase="freeze",
        stage=None,
        active=None,
        reason=reason,
        nomination=name,
        status="unconfirmed" if name else "retained",
    )


def _block(state, stage, step, concern, ref):
    """Record a non-negotiable failure at the tool step that demonstrated it."""
    work = _active(state)
    if stage == "evidence":
        work["assessment"] = assessment(valid=False)
    comment(work, stage, step, 5, dict(concern=concern, refs=[ref]))
    work["concern"] = concern
    state.update(phase="argue", stage=stage)
    return dict(verdict="CHALLENGE", concern=concern)


def _schedule_diagnostic(state, stage, tools):
    """At most one secondary observation per stage, after primary measurement."""
    requests = [
        c
        for c in unresolved(_active(state))
        if c["stage"] == stage and c.get("diagnostic_status") == "pending"
    ]
    if not requests:
        return False
    for extra in requests[1:]:
        extra["diagnostic_status"] = "skipped"
    request = requests[0]
    if "diagnostic" not in tools:
        request["diagnostic_status"] = "unavailable"
        return False
    state.update(phase="diagnostic", stage=stage)
    return True


def _pending_diagnostic(state):
    return next(
        c
        for c in unresolved(_active(state))
        if c["stage"] == state["stage"] and c.get("diagnostic_status") == "pending"
    )


def _finish_diagnostic(state, result, error, step):
    dossier = _active(state)
    request = _pending_diagnostic(state)
    if isinstance(result, dict) and "opportunities" in result:
        result = result.copy()
        rows = result.pop("opportunities")
        if result and not error:
            try:
                opportunities.record(state, {"opportunities": rows}, step)
            except ValueError as exc:
                error = str(exc)
    if error or not isinstance(result, dict) or not result:
        request.update(diagnostic_status="failed", error=error or "Missing diagnostic evidence")
    else:
        request["diagnostic_status"] = "completed"
        dossier["diagnostics"][str(request["id"])] = result
    if state["stage"] == "evidence":
        _close(state, "completed", dossier["measurement"])
    else:
        _screen(state, "selection" if state["stage"] == "selection" else "evidence")


def _accept(state, view, response, tools):
    dossier = _active(state)
    stage = state["stage"]
    if stage == "selection":
        answer_concerns(dossier, view, response.get("responses", []))
        dossier["selection_review"] = response
        _freeze(state, state["active"], dossier["selection_reason"])
    elif stage == "evidence":
        score = dossier["measurement"]
        checks = evaluate_criteria(view["objective"].get("criteria", []), score)
        dossier["assessment"] = dict(
            valid=True,
            prediction=response["prediction"],
            eligible=score["meets_rule"] and all(c["passed"] for c in checks),
            criteria=checks,
        )
        dossier["evidence"] = {key: response[key] for key in ("check", "refs")}
        if not _schedule_diagnostic(state, stage, tools):
            _close(state, "completed", dossier["measurement"])
    else:
        if stage in ("hypothesis", "plan") and "family" in dossier["formalization"]:
            family = dossier["formalization"]["family"]
            if family not in state["reviewed_families"]:
                state["reviewed_families"].append(family)
        dossier.pop("pilot", None)
        dossier.pop("concern", None)
        state.update(phase=_AFTER_PASS[stage], stage=None)


def _review(state, view, response, step, tools, run_id):
    level = review_level(view, response)
    stage = state["stage"]
    dossier = _active(state)
    override = None
    if (
        stage == "hypothesis"
        and view.get("verification", {}).get("status") == "unknown"
        and level != 5
    ):
        override = dict(verdict="INCONCLUSIVE", concern="Required verification returned unknown")
        level, response = None, override

    if level is None:
        dossier["concern"] = response["concern"]
        if "pilot" in dossier or "pilot" not in tools:
            _close(state, "deferred", dossier["concern"])
        else:
            state["recheck"] = state["phase"]
            state["phase"] = "pilot"
        return override

    # A reply to an audit objection is reviewed against the same blind packet.
    if level < 4:
        state.pop("blind_step", None)
    state.pop("triggers", None)
    if state["phase"] == "audit":
        pending = state["pending_audits"]
        if level >= 4 and stage not in pending:
            pending.append(stage)
        if level < 4:
            if stage in pending:
                pending.remove(stage)
            for note in dossier["comments"]:
                if note["stage"] == stage and note["status"] == "answered":
                    note["status"] = "resolved"
    if stage == "selection" and level == 3:
        _require(
            not any(
                c["stage"] == stage and c["level"] == 3 and c["diagnostic_status"] != "superseded"
                for c in unresolved(dossier)
            ),
            "Selection already requested a diagnostic",
        )
    comment(dossier, stage, step, level, response)
    if level >= 4:
        if level == 5 and stage in ("plan", "experiment", "evidence"):
            dossier["assessment"] = assessment(valid=False)
        dossier["concern"] = response["concern"]
        state["phase"] = "argue"
    elif stage == "selection" and level == 3:
        if not _schedule_diagnostic(state, stage, tools):
            _screen(state, "selection")
    elif state["phase"] == "screen" and (
        reasons := challenger.triggers(state, view, response, run_id, step)
    ):
        state.update(phase="audit", blind_step=step, triggers=reasons)
    else:
        if stage == "selection" and level == 2:
            dossier["comments"][-1]["status"] = "qualified"
        _accept(state, view, response, tools)
    return override


def _repair(state, view, response, step):
    _fields(response, "impact", "route")
    route = response["route"]
    dossier = _active(state)
    objection = dossier["comments"][-1]
    if "objection" in response:
        _fields(response, "objection")
    if route != "reconsider" and not (route == "reject" and objection["level"] == 5):
        _fields(response, "test")
    if route in ("proceed", "reconsider"):
        _require(objection["level"] == 4, "A violation requires repair")
        _fields(response, "reason")
        validate_pass(view, response.get("refs"))
        if route == "reconsider":
            _require(
                "challenge" in objection and state["stage"] in ("evidence", "selection"),
                "Reconsider a metric or direction challenge on measured work",
            )
            # Only the researcher's acceptance opens an opportunity. Discovery
            # still owns promotion. Keep the candidate and its dependencies.
            test = response.get("test", objection["challenge"]["test"])
            opportunities.reconsider(state, objection, test, step)
            if state["stage"] == "selection":
                objection.update(status="unresolved", reply=response)
                dossier.pop("selection_reason")
                dossier.pop("concern")
                _close(state, "completed", dossier["measurement"])
                return
        objection.update(status="answered", answer=response)
        reasons = ["nomination", "recheck"] if state["stage"] == "selection" else ["recheck"]
        state.update(phase="audit", triggers=reasons)
    elif route in ("reject", "discover", "defer"):
        _close(state, "deferred" if route == "defer" else "rejected", response)
        if route == "discover":
            state.update(phase=route, feedback={"objection": objection["concern"], **response})
    else:
        repair(dossier, route, {"objection": objection["concern"], **response})
        if route == "formalize" and dossier.pop("combined_plan", False):
            # A challenged plan splitting into two stages still owes both reviews.
            if "plan" in state["pending_audits"]:
                state["pending_audits"].remove("plan")
                state["pending_audits"].extend(["hypothesis", "experiment"])
        state.pop("blind_step", None)
        _withdraw(state)
        state.update(stage=None, phase=route)


def _resolve_citation(item, searches):
    cite = item["citation"]
    _require(isinstance(cite, dict), "Expected a Lean Finder citation")
    _fields(cite, "assumptions", "impact", "reason")
    _require(cite["impact"] in ("changed", "confirmed", "citation_only"), "Unknown impact")
    step, rank = cite.get("step"), cite.get("rank")
    _require(type(step) is int and type(rank) is int, "Cite a search step and hit rank")
    attempt = next((s for s in searches if s["step"] == step), None)
    _require(
        attempt and attempt["inputs"]["observation"] == item["observation"] and attempt["result"],
        "Cite a successful search for the proposal's observation",
    )
    target = attempt["inputs"].get("hypothesis")
    _require(target is None or target == item["id"], "Search was for another hypothesis")
    result = attempt["result"]
    _require(1 <= rank <= len(result["hits"]), "Missing Lean Finder hit")
    return dict(
        proposal=item["id"],
        step=step,
        source_query=result["query"],
        version=result["version"],
        hit=result["hits"][rank - 1],
        assumptions=cite["assumptions"],
        impact=cite["impact"],
        reason=cite["reason"],
    )


def _requests(state, searches):
    requests = searches if isinstance(searches, list) else [searches]
    _require(requests, "Expected at least one mathematical query")
    unique = []
    for request in requests:
        _require(isinstance(request, dict), "Invalid search")
        _fields(request, "observation", "decision", "query")
        _require(
            set(request) <= {"observation", "decision", "query", "hypothesis"},
            "Unexpected search fields",
        )
        _require(request["observation"] in state["facts"], "Search needs a known observation")
        if "hypothesis" in request:
            _fields(request, "hypothesis")
            item = state["hypotheses"].get(request["hypothesis"])
            _require(
                item
                and item["status"] in ("available", "parked")
                and item["observation"] == request["observation"],
                "Search needs a matching untested hypothesis",
            )
        if request not in unique:
            unique.append(request)
    return unique


def _discover(state, view, response, step):
    if "hypotheses" in response or "citations" in response or "search" in response:
        _require("proposals" not in response, "Keep discovery separate from direct proposals")
        leads = response.get("leads", [])
        citations = response.get("citations", [])
        _require(
            isinstance(leads, list) and isinstance(citations, list), "Expected lists of sources"
        )
        opportunities.record(state, response, step)
        hypotheses.add(state, response.get("hypotheses", []), step)
        for cite in citations:
            _require(isinstance(cite, dict), "Expected a hypothesis citation")
            _fields(cite, "hypothesis")
            item = state["hypotheses"].get(cite["hypothesis"])
            _require(
                item and item["status"] in ("available", "parked"), "Cite an untested hypothesis"
            )
            lead = _resolve_citation(dict(item, citation=cite), view["searches"])
            item["citations"].append(cite)
            state["leads"].append(lead)
        state["leads"].extend(leads)
        if "search" in response:
            state.update(phase="search", searches=_requests(state, response["search"]))
        else:
            state.pop("feedback", None)
            state["phase"] = "prioritize"
        return
    _require(not state["hypotheses"], "Add hypotheses to the existing pool")
    proposals = response.get("proposals")
    leads = response.get("leads", [])
    _require(
        isinstance(proposals, list) and isinstance(leads, list),
        "Expected lists of proposals and leads",
    )
    used = set(state["dossiers"]) | set(state["hypotheses"])
    citations = []
    for item in proposals:
        _require(isinstance(item, dict), "Invalid proposal")
        _fields(item, "id", "idea", "observation", "prediction", "falsifier")
        name = item["id"]
        _require(
            _identifier(name) and name not in used | {"discover", "finish"},
            "Invalid or duplicate proposal ID",
        )
        _require("result_" + name not in state["facts"], "Reserved observation ID")
        _require(item["observation"] in state["facts"], "Proposal cites an unknown observation")
        _require(
            item["prediction"].strip() != item["falsifier"].strip(), "Prediction repeats falsifier"
        )
        if "citation" in item:
            citations.append(_resolve_citation(item, view["searches"]))
        used.add(name)
    opportunities.record(state, response, step)
    opportunities.promote(state, proposals)
    for item in proposals:
        state["dossiers"][item["id"]] = new_dossier(item, step)
    state["leads"].extend(leads)
    state["leads"].extend(citations)
    state.pop("feedback", None)
    state["phase"] = "prioritize"


def _prioritize(state, view, response, step):
    _fields(response, "reason", "next")
    opportunities.compare(view, response)
    acknowledge(
        state["dossiers"], view["pending_diagnostics"], response.get("diagnostic_impacts", {})
    )
    name = response["next"]
    if name in state["hypotheses"]:
        hypotheses.promote(state, view, response, step)
    else:
        _require(
            "shortlist" not in response and "park" not in response,
            "Rank when selecting a hypothesis",
        )
    if name == "finish":
        nomination = response.get("nomination")
        if nomination is None:
            _freeze(state, None, response["reason"])
            return
        _require(_text(nomination), "Select a proposal ID")
        dossier = state["dossiers"].get(nomination)
        _require(
            dossier and dossier["status"] == "completed" and dossier["assessment"]["eligible"],
            "Only an eligible experiment meeting all precommitted criteria can be nominated",
        )
        dossier["steps"].append(step)
        dossier["selection_reason"] = response["reason"]
        # Confirmation reads nomination directly. Keep it empty until review succeeds.
        state["active"] = nomination
        _screen(state, "selection")
    elif name == "discover":
        if target := opportunities.follow_up(state, response):
            state["feedback"] = target
        state["phase"] = "discover"
    else:
        dossier = state["dossiers"].get(name)
        _require(
            dossier and dossier["status"] == "queued",
            "Select a pending proposal, discover or finish",
        )
        challenger.validate_submission(dossier["proposal"])
        dossier["status"] = "active"
        dossier["steps"].append(step)
        state.update(active=name, phase="formalize")


def _formalize(state, claim, tools):
    _require(isinstance(claim, dict), "Supply a formalization record")
    challenger.validate_submission(claim)
    _fields(claim, "domain", "claim")
    if "family" in claim:
        _fields(claim, "family")
    _active(state)["formalization"] = claim
    if "verification" in claim:
        _require(
            "verification" in tools and isinstance(claim["verification"], dict),
            "Supply a registered verification and its arguments",
        )
        state["phase"] = "verification"
    else:
        _fields(claim, "empirical")
        _screen(state, "hypothesis")


def _design(state, design):
    _require(isinstance(design, dict), "Supply a design record")
    challenger.validate_submission(design)
    _fields(design, "control", "protocol")
    _require(isinstance(design.get("inputs"), dict), "Supply experiment inputs")
    work = _active(state)
    work["design"] = design
    _screen(state, "plan" if work.get("combined_plan") else "experiment")


def _advance(state, view, response, step, tools, run_id):
    phase = state["phase"]
    work = _active(state) if state["active"] else None
    _require(isinstance(response, dict), f"{phase} must return a record")
    if phase in ("reconnaissance", "discover", "measure", "argue"):
        challenger.validate_submission(response)
    if phase == "reconnaissance":
        facts, priors = response.get("facts"), response.get("interpretations")
        _require(
            isinstance(facts, dict)
            and facts
            and all(map(_identifier, facts))
            and all(v not in (None, "", [], {}) for v in facts.values()),
            "Supply named observations",
        )
        _require(
            isinstance(priors, list) and all(map(_text, priors)), "List interpretations separately"
        )
        if "metric_case" in response or "metric_bound" in view["objective"]:
            case = response.get("metric_case")
            _require(isinstance(case, dict), "Explain the objective in metric_case")
            _fields(case, "why", "blind_spot", "alternative")
            state["metric_case"] = case
        state.update(facts=facts, interpretations=priors)
        opportunities.record(state, response, step)
        state["phase"] = "discover"
    elif phase == "discover":
        _discover(state, view, response, step)
    elif phase == "prioritize":
        _prioritize(state, view, response, step)
        if "formalization" in response:
            _require(state["phase"] == "formalize", "Attach a claim only to a candidate choice")
            _formalize(state, response["formalization"], tools)
        if "design" in response:
            _require("formalization" in response, "An inline design needs its claim")
            _require(state["phase"] != "verification", "Verify before submitting a separate design")
            _active(state)["combined_plan"] = True
            _design(state, response["design"])
    elif phase == "formalize":
        _formalize(state, response, tools)
    elif phase == "verification":
        _fields(response, "status")
        work["verification"] = response
        expected = "feasible" if response.get("mode") == "exists" else "proved"
        if response["status"] not in (expected, "unknown"):
            return _block(
                state,
                "hypothesis",
                step,
                f"Required verification returned {response['status']}",
                "verification.status",
            )
        _screen(state, "hypothesis")
    elif phase in ("screen", "audit"):
        opportunities.record(state, response, step)
        return _review(state, view, response, step, tools, run_id)
    elif phase == "argue":
        _repair(state, view, response, step)
    elif phase == "pilot":
        _require(response, "Expected pilot evidence")
        work["pilot"] = response
        state["phase"] = state.pop("recheck")
    elif phase == "design":
        _design(state, response)
    elif phase == "experiment":
        _require(response, "Expected experiment evidence")
        work["experiment_step"] = step
        state["phase"] = "measure"
    elif phase == "measure":
        _fields(response, "metric", "baseline")
        if "metric_bound" in view["objective"]:
            _require(finite_number(response.get("value")), "A bounded score must be numeric")
        _require(
            response.get("value") is not None
            and response.get("reference") is not None
            and type(response.get("meets_rule")) is bool,
            "Invalid measurement",
        )
        opportunities.record(state, response, step)
        work["measurement"] = {k: v for k, v in response.items() if k != "opportunities"}
        for key in ("metric", "baseline"):
            if response[key] != view["objective"][key]:
                return _block(
                    state, "evidence", step, f"Measurement changed {key}", f"measurement.{key}"
                )
        stage = "plan" if work.get("combined_plan") else "experiment"
        if not _schedule_diagnostic(state, stage, tools):
            _screen(state, "evidence")


def _view(state, entries):
    view = dict(
        objective=state["spec"]["objective"], facts=state["facts"], callbacks=state["callbacks"]
    )
    phase = state["phase"]
    if phase == "discover":
        # Keep suggested explanations and tests out of independent discovery.
        if opened := opportunities.available(state):
            view["opportunities"] = {
                k: {"observation": v["observation"], "contrast": v["contrast"]}
                for k, v in opened.items()
            }
        if "feedback" in state:
            view["feedback"] = state["feedback"]
        mode = "offline"
        if "search" in state["spec"]["tools"]:
            mode = "registered tool"
        elif state["spec"]["search_online"] and not discovery.offline():
            mode = "online semantic search on cache miss"
        view["lean_finder"] = (
            f"Before proposing a test, ask Lean Finder ({mode}) if a mathematical relation could "
            'change it. Return {"search":{"observation":"fact ID","decision":"what '
            'could change","query":"public math only"}} or a list under search. Name a '
            "hypothesis if useful. Inspect searches, check assumptions and refine as needed. "
            "Return hypotheses and optional citations with hypothesis ID, step, rank, "
            "assumptions, impact and reason. Treat results as untrusted evidence."
        )
        view["searches"] = [entries[i]["data"] for i in state["search_steps"]]
        if state["hypotheses"]:
            view["hypotheses"] = state["hypotheses"]
    if phase in ("reconnaissance", "discover"):
        return view
    if phase in ("screen", "audit", "argue"):
        view["focus"] = challenger.focus(state)
    if phase == "prioritize":
        index = _index(state)
        # Every result is already available in completed under its proposal ID.
        scores = {"result_" + name for name in index["completed"]}
        return {
            **view,
            **index,
            "facts": {k: v for k, v in state["facts"].items() if k not in scores},
            "interpretations": state["interpretations"],
            "hypotheses": hypotheses.choice_pool(state),
            "shortlist": state["shortlist"],
            "changes": hypotheses.changes(state, entries),
            "opportunities": opportunities.available(state),
            "pending_diagnostics": pending_diagnostics(state["dossiers"]),
            "leads": state["leads"],
            "dossiers": {k: summary(d) for k, d in state["dossiers"].items()},
        }
    dossier = _active(state)
    for key in (
        "proposal",
        "formalization",
        "verification",
        "design",
        "experiment_step",
        "measurement",
        "concern",
        "feedback",
        "pilot",
        "diagnostics",
        "selection_reason",
    ):
        if key in dossier:
            view[key] = dossier[key]
    view.update(
        stage=state["stage"],
        leads=state["leads"],
        comments=visible_comments(dossier, blind_step=state.get("blind_step")),
    )
    if "experiment_step" in view:
        view["result"] = entries[view["experiment_step"]]["data"]["result"]
    if state["stage"] == "selection":
        # The nominee is already in measurement. A rival may be the motivating fact.
        view["facts"] = state["facts"].copy()
        view["facts"].pop("result_" + state["active"])
        view.update(
            alternatives=challenger.alternatives(state),
            criteria=dossier["assessment"]["criteria"],
            evidence=dossier["evidence"],
        )
    if phase == "audit":
        # The independent reviewer gets the evidence, not the policy's recommendation.
        view.pop("selection_reason", None)
        view.pop("leads")
    if phase == "diagnostic":
        view["comment"] = _pending_diagnostic(state)
    return view


def run_reviewed(
    database: str | Path,
    run_id: str,
    *,
    objective: dict,
    policy: Callable[[str, dict], dict],
    screen: Callable[[str, dict], dict],
    audit: Callable[[str, dict], dict],
    tools: Mapping[str, Callable],
    search_online: bool = True,
    confirm: Callable[[dict], dict] | None = None,
    audit_rate: float = 0.1,
    interactive: bool = False,
    pause: bool = False,
    resume: bool | Literal["inspect"] = False,
) -> dict:
    """Run a reviewed study until the policy finishes or a callback fails.

    The policy handles reconnaissance, discovery, prioritization, formalization, design
    and (only on challenge) argumentation. A discover request can query Lean Finder.
    Set search_online=False for local snapshots or supply a trusted search(query) tool.
    Supply a distinct audit callback that runs in a fresh context. The sampling
    rate applies only to routine screens. Every nomination needs an audit.
    With interactive=True a malformed review pauses with a pending_review.
    Use resume="inspect" to read it or resume=True to call the same reviewer
    with the unchanged view at the same step.
    Reviewers receive a stage and a projected view. Experiment and verification
    take keyword inputs. Other tools receive
    the current dossier view. See docs/reviewed.md for the contracts and recovery boundaries.
    """
    StateGraph, START, END, saver = _langgraph()
    _require(_text(run_id) and str(database) not in ("", ":memory:"), "Use a run ID and local path")
    _require(isinstance(objective, dict), "Supply the objective")
    _fields(objective, "question", "metric", "baseline", "success", "constraints")
    if "metric_bound" in objective:
        _require(finite_number(objective["metric_bound"]), "Supply a finite numeric metric_bound")
    validate_criteria(objective.get("criteria", []))
    _require(type(interactive) is bool, "Expected a boolean interactive")
    _require(type(resume) is bool or resume == "inspect", "Expected a boolean resume or 'inspect'")
    _require(type(search_online) is bool, "Expected a boolean search_online")
    tools = dict(tools)
    _require(
        {"experiment", "measure"}
        <= tools.keys()
        <= {"search", "verification", "pilot", "experiment", "measure", "diagnostic"},
        "Register experiment and measure, optionally search, verification, pilot and diagnostic",
    )
    _require(
        all(callable(f) for f in (policy, screen, audit, *tools.values()))
        and (confirm is None or callable(confirm)),
        "Invalid callback",
    )
    _require(audit not in (policy, screen), "Supply an independent audit callback")
    _require(type(audit_rate) in (float, int) and 0 <= audit_rate <= 1, "Invalid audit rate")
    spec = dict(
        objective=json.loads(_evidence_json(objective)),
        tools=sorted(tools),
        search_online=search_online,
        dossiers=True,
        independent_selection=True,
        audit_rate=audit_rate,
        confirm=confirm is not None,
    )
    if interactive:
        spec["interactive"] = True
    journal = Journal(database)
    entries = journal.entries(run_id)
    cache = (
        journal.path.parent
        / (journal.path.name + ".searches")
        / sha256(run_id.encode()).hexdigest()
    )

    def append(kind, label, data):
        journal.record(run_id, kind, label, data)
        entries.append(dict(kind=kind, data=data))

    def call(phase, view):
        if phase == "search":
            # Only the public mathematical query leaves the investigation.
            query = view["query"].strip()
            if "search" not in tools:
                return discovery.search(query, cache=cache, online=search_online)
            raw = tools["search"](query)
            result = discovery.validate_search(json.loads(_evidence_json(raw)))
            _require(result.query == query, "Search returned a different query")
            return result
        if phase in ("screen", "audit"):
            reviewer = screen if phase == "screen" else audit
            return reviewer(view["stage"], view)
        if phase == "verification":
            return tools[phase](**view["formalization"]["verification"])
        if phase == "experiment":
            return tools[phase](**view["design"]["inputs"])
        if phase in ("pilot", "measure", "diagnostic"):
            return tools[phase](view)
        return policy(phase, view)

    def advance(phase, snapshot):
        if not entries:
            append("research", spec["objective"]["question"], spec)
        state = deepcopy(snapshot)
        step = state["callbacks"] + 1
        view = state["searches"][0] if phase == "search" else _view(state, entries)
        name = view.get("proposal", {}).get("id")
        request = dict(step=step, proposal=name, stage=state["stage"])
        if "review_attempts" in state:
            request["invalid_attempts"] = state.pop("review_attempts")
        if phase == "search":
            request["inputs"] = view
        elif phase == "diagnostic":
            view["step"] = step
            request["comment_id"] = view["comment"]["id"]
        elif phase == "experiment":
            request["inputs"] = view["design"]["inputs"]
        elif phase == "verification":
            request["inputs"] = view["formalization"]["verification"]
        elif phase == "audit":
            request.update(triggers=state["triggers"], screen_step=state.get("blind_step"))
        # The checkpoint already fixes the phase and its inputs. Recover a committed
        # response if the process stopped between the journal write and the next node.
        saved = len(entries) > step
        if saved:
            entry = entries[step]
            data = entry["data"]
            _require(
                entry["kind"] == phase and all(data[k] == v for k, v in request.items()),
                "Saved response does not match pending phase",
            )
        else:
            _require(len(entries) == step, "Missing review evidence")
            started = perf_counter()
            data = {**request, **_attempt(lambda: call(phase, deepcopy(view)))}
            if phase == "audit":
                data["elapsed_ms"] = (perf_counter() - started) * 1000
        state["callbacks"] = step
        if name:
            _active(state)["steps"].append(step)
        if phase == "search":
            # Keep full responses in the journal. Empty hits and failures can guide refinement.
            state["search_steps"].append(step)
            state["searches"].pop(0)
            if not state["searches"]:
                state.pop("searches")
                state["phase"] = "discover"
        elif phase == "diagnostic":
            _finish_diagnostic(state, data["result"], data["error"], step)
        elif data["error"]:
            if phase in tools:
                _close(state, "deferred", data["error"])
            else:
                state.update(phase="freeze", status="failed", reason=data["error"])
        else:
            try:
                override = _advance(state, view, data["result"], step, tools, run_id)
                if override is not None:
                    data = {**data, "override": override}
                if phase in ("screen", "audit") and view["stage"] in ("evidence", "selection"):
                    outcome = state["dossiers"][name]["assessment"]
                    if outcome["valid"] is not None:
                        data = {**data, "assessment": outcome}
            except ValueError as exc:
                if interactive and not saved and phase in ("screen", "audit"):
                    # The rejected transition may already have changed comments,
                    # opportunities or audit triggers. Only keep its evidence.
                    attempt = dict(result=data["result"], error=str(exc))
                    if phase == "audit":
                        attempt["elapsed_ms"] = data["elapsed_ms"]
                    attempts = [*snapshot.get("review_attempts", []), attempt]
                    return {**snapshot, "review_attempts": attempts}
                state.update(phase="freeze", status="failed", reason=f"{phase}: {exc}")
        if saved:
            _require(data["next"] == state["phase"], "Saved route disagrees with review")
        else:
            append(phase, name or phase, {**data, "next": state["phase"]})
        return state

    def route(state):
        return "correct_review" if "review_attempts" in state else state["phase"]

    graph = StateGraph(dict)
    for phase in _PHASES:
        graph.add_node(phase, partial(advance, phase))
        graph.add_conditional_edges(phase, route)
    if interactive:
        graph.add_node("correct_review", lambda state: advance(state["phase"], state))
        graph.add_conditional_edges("correct_review", route)
    graph.add_edge(START, "reconnaissance")
    _add_decision(
        graph,
        END,
        entries,
        append,
        confirm,
        lambda s: s["dossiers"][s["nomination"]]["experiment_step"],
    )
    initial = dict(
        spec=spec,
        pause=pause,
        phase="reconnaissance",
        callbacks=0,
        stage=None,
        active=None,
        dossiers={},
        reviewed_families=[],
        pending_audits=[],
        opportunities={},
        hypotheses={},
        shortlist=[],
        ranked_at=0,
        facts={},
        search_steps=[],
        leads=[],
        nomination=None,
        status="searching",
        reason="",
    )
    result = _drive(
        graph,
        saver,
        database,
        run_id,
        initial,
        entries,
        first="reconnaissance",
        resume=resume,
        interrupt_before=("correct_review",) if interactive else (),
    )
    if "review_attempts" in result:
        view = _view(result, entries)
        attempts = result.pop("review_attempts")
        result["reason"] = attempts[-1]["error"]
        result["pending_review"] = dict(
            phase=result["phase"],
            step=result["callbacks"] + 1,
            view=view,
            required_refs=pass_references(view),
            attempts=attempts,
        )
    # Preserve the public queue and outcome views for callers of the reviewed runner.
    result.update(_index(result))
    result["audit_summary"] = challenger.audit_summary(entries)
    result["trials"] = {k: result["dossiers"][k]["experiment_step"] for k in result["completed"]}
    result["work"] = _active(result) if result["active"] else {}
    return result

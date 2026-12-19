"""Bounded research with independent discovery, three screens and a sealed decision."""

from __future__ import annotations

from copy import deepcopy
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from typing import Callable, Mapping

from .graph import _add_decision, _attempt, _drive, _langgraph, _text
from .journal import Journal, _evidence_json


_PHASES = (
    "reconnaissance",
    "discover",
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
)
_AFTER_PASS = {"hypothesis": "design", "experiment": "experiment"}


def _require(condition, message):
    if not condition:
        raise ValueError(message)


def _fields(record, *keys):
    for key in keys:
        _require(_text(record.get(key)), f"Missing or empty {key}")


def _identifier(name):
    return _text(name) and "." not in name


def _validate_pass(view, refs):
    """Require resolvable references on both sides of the comparison at each gate."""
    _require(isinstance(refs, list) and all(map(_text, refs)), "PASS needs evidence references")
    for path in refs:
        value = view
        for key in path.split("."):
            _require(isinstance(value, dict) and key in value, f"Unknown evidence {path}")
            value = value[key]
        _require(value not in (None, "", [], {}), f"Empty evidence {path}")
    fact = "facts." + view["proposal"]["observation"]
    claim = "verification.status" if "verification" in view else "formalization.claim"
    # Two matching labels can be true while the measured outcome gets worse.
    required = {
        "hypothesis": ((fact,), (claim,)),
        "experiment": (("formalization.claim",), ("design.inputs", "design.protocol")),
        "evidence": (("objective.metric", "objective.success"), ("measurement.value",)),
    }
    for choices in required[view["stage"]]:
        _require(
            any(r == key or r.startswith(key + ".") for r in refs for key in choices),
            f"PASS needs a reference to {' or '.join(choices)}",
        )
    if "pilot" in view:
        _require(any(r.startswith("pilot.") for r in refs), "PASS must cite the pilot")


def _screen(state, stage):
    state.update(phase="screen", stage=stage)
    state["work"].pop("pilot", None)
    state["work"].pop("concern", None)


def _close(state, outcome, evidence):
    work = state["work"]
    name = work["proposal"]["id"]
    state[outcome][name] = evidence
    if outcome == "completed":
        state["trials"][name] = work["experiment_step"]
        state["facts"]["result_" + name] = evidence
    state.pop("recheck", None)
    state.update(work={}, stage=None, phase="prioritize")


def _override(view):
    """Check hard prerequisites even when the reviewer missed a contradiction."""
    if view["stage"] == "hypothesis" and "verification" in view:
        check = view["verification"]
        expected = "feasible" if check.get("mode") == "exists" else "proved"
        if check["status"] != expected:
            verdict = "INCONCLUSIVE" if check["status"] == "unknown" else "CHALLENGE"
            return dict(
                verdict=verdict, concern=f"Required verification returned {check['status']}"
            )
    if view["stage"] == "evidence":
        for key in ("metric", "baseline"):
            if view["measurement"][key] != view["objective"][key]:
                return dict(verdict="CHALLENGE", concern=f"Measurement changed {key}")


def _review(state, view, response, sampled, pilot_available):
    verdict = response.get("verdict")
    stage = state["stage"]
    work = state["work"]
    override = None
    if verdict == "PASS":
        _validate_pass(view, response.get("refs"))
        override = _override(view)
        if override is not None:
            response = override
            verdict = override["verdict"]
    if verdict == "PASS":
        if sampled:
            state["phase"] = "audit"
        elif stage == "evidence":
            _close(state, "completed", work["measurement"])
        else:
            work.pop("pilot", None)
            work.pop("concern", None)
            state.update(phase=_AFTER_PASS[stage], stage=None)
        return

    _require(verdict in ("CHALLENGE", "INCONCLUSIVE"), "Invalid screening verdict")
    _fields(response, "concern")
    work["concern"] = response["concern"]
    if verdict == "CHALLENGE":
        state["phase"] = "argue"
    elif "pilot" in work or not pilot_available:
        _close(state, "deferred", work["concern"])
    else:
        state["recheck"] = state["phase"]
        state["phase"] = "pilot"
    return override


def _repair(state, response):
    _fields(response, "objection", "impact", "test", "route")
    route = response["route"]
    if route in ("reject", "discover", "defer"):
        _close(state, "deferred" if route == "defer" else "rejected", response)
        if route == "discover":
            state.update(phase=route, feedback=response)
        return
    keep = {
        "formalize": ("proposal",),
        "design": ("proposal", "formalization", "verification"),
        "measure": ("proposal", "formalization", "verification", "design", "experiment_step"),
    }
    _require(route in keep, "Invalid repair route")
    work = state["work"]
    if route == "design":
        _require("design" in work, "Design cannot bypass hypothesis review")
    if route == "measure":
        _require("measurement" in work, "Remeasurement requires an existing measurement")
    state["work"] = {key: work[key] for key in keep[route] if key in work}
    state["work"]["feedback"] = response
    state.update(stage=None, phase=route)


def _discover(state, response):
    proposals = response.get("proposals")
    leads = response.get("leads", [])
    _require(
        isinstance(proposals, list) and isinstance(leads, list),
        "Expected lists of proposals and leads",
    )
    used = {p["id"] for p in state["queue"]}
    used.update(state["completed"], state["rejected"], state["deferred"])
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
        used.add(name)
    state["queue"].extend(proposals)
    state["leads"].extend(leads)
    state.pop("feedback", None)
    state["phase"] = "prioritize"


def _prioritize(state, response):
    _fields(response, "reason", "next")
    name = response["next"]
    if name == "finish":
        nomination = response.get("nomination")
        if nomination is not None:
            _require(
                _text(nomination)
                and nomination in state["completed"]
                and state["completed"][nomination]["meets_rule"],
                "Only a screened experiment meeting the original rule can be nominated",
            )
        state.update(
            phase="freeze",
            reason=response["reason"],
            nomination=nomination,
            status="unconfirmed" if nomination else "retained",
        )
    elif name == "discover":
        state["phase"] = "discover"
    else:
        for index, item in enumerate(state["queue"]):
            if item["id"] == name:
                state.update(work={"proposal": state["queue"].pop(index)}, phase="formalize")
                return
        raise ValueError("Select a pending proposal, discover or finish")


def _advance(state, view, response, step, sampled, tools):
    phase = state["phase"]
    work = state["work"]
    _require(isinstance(response, dict), f"{phase} must return a record")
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
        state.update(facts=facts, interpretations=priors, phase="discover")
    elif phase == "discover":
        _discover(state, response)
    elif phase == "prioritize":
        _prioritize(state, response)
    elif phase == "formalize":
        _fields(response, "domain", "claim")
        work["formalization"] = response
        if "verification" in response:
            _require(
                "verification" in tools and isinstance(response["verification"], dict),
                "Supply a registered verification and its arguments",
            )
            state["phase"] = "verification"
        else:
            _fields(response, "empirical")
            _screen(state, "hypothesis")
    elif phase == "verification":
        _fields(response, "status")
        work["verification"] = response
        _screen(state, "hypothesis")
    elif phase in ("screen", "audit"):
        return _review(state, view, response, sampled, "pilot" in tools)
    elif phase == "argue":
        _repair(state, response)
    elif phase == "pilot":
        _require(response, "Expected pilot evidence")
        work["pilot"] = response
        state["phase"] = state.pop("recheck")
    elif phase == "design":
        _fields(response, "control", "protocol")
        _require(isinstance(response.get("inputs"), dict), "Supply experiment inputs")
        work["design"] = response
        _screen(state, "experiment")
    elif phase == "experiment":
        _require(response, "Expected experiment evidence")
        work["experiment_step"] = step
        state["phase"] = "measure"
    elif phase == "measure":
        _fields(response, "metric", "baseline")
        _require(
            response.get("value") is not None
            and response.get("reference") is not None
            and type(response.get("meets_rule")) is bool,
            "Invalid measurement",
        )
        work["measurement"] = response
        _screen(state, "evidence")


def _view(state, entries):
    view = dict(
        objective=state["spec"]["objective"], facts=state["facts"], remaining=state["remaining"]
    )
    phase = state["phase"]
    if phase == "discover" and "feedback" in state:
        view["feedback"] = state["feedback"]
    if phase in ("reconnaissance", "discover"):
        return view
    if phase == "prioritize":
        return {
            **view,
            **{
                k: state[k]
                for k in ("interpretations", "queue", "leads", "completed", "deferred", "rejected")
            },
        }
    view.update(state["work"], stage=state["stage"], leads=state["leads"])
    if "experiment_step" in view:
        view["result"] = entries[view["experiment_step"]]["data"]["result"]
    return view


def run_reviewed(
    database: str | Path,
    run_id: str,
    *,
    objective: dict,
    budget: int,
    policy: Callable[[str, dict], dict],
    screen: Callable[[str, dict], dict],
    tools: Mapping[str, Callable],
    confirm: Callable[[dict], dict] | None = None,
    audit: Callable[[str, dict], dict] | None = None,
    audit_rate: float = 0.1,
    pause: bool = False,
    resume: bool = False,
) -> dict:
    """Run one reviewed study. Each research callback costs one unit, including reviews.

    The policy handles reconnaissance, discovery, prioritization, formalization, design
    and (only on challenge) argumentation. Reviewers receive a stage and a projected
    view. Experiment and verification take keyword inputs. Measurement and pilot take
    the current view. See docs/reviewed.md for the contracts and recovery boundaries.
    """
    StateGraph, START, END, saver = _langgraph()
    _require(_text(run_id) and str(database) not in ("", ":memory:"), "Use a run ID and local path")
    _require(type(budget) is int and budget > 0, "Expected a positive integer budget")
    _require(isinstance(objective, dict), "Supply the objective")
    _fields(objective, "question", "metric", "baseline", "success", "constraints")
    tools = dict(tools)
    _require(
        {"experiment", "measure"}
        <= tools.keys()
        <= {"verification", "pilot", "experiment", "measure"},
        "Register experiment and measure, optionally verification and pilot",
    )
    _require(
        all(callable(f) for f in (policy, screen, *tools.values()))
        and all(f is None or callable(f) for f in (audit, confirm)),
        "Invalid callback",
    )
    _require(type(audit_rate) in (float, int) and 0 <= audit_rate <= 1, "Invalid audit rate")
    spec = dict(
        objective=json.loads(_evidence_json(objective)),
        budget=budget,
        tools=sorted(tools),
        audit_rate=audit_rate if audit is not None else None,
        confirm=confirm is not None,
    )
    journal = Journal(database)
    entries = journal.entries(run_id)

    def append(kind, label, data):
        journal.record(run_id, kind, label, data)
        entries.append(dict(kind=kind, data=data))

    def call(phase, view):
        if phase in ("screen", "audit"):
            reviewer = screen if phase == "screen" else audit
            return reviewer(view["stage"], view)
        if phase == "verification":
            return tools[phase](**view["formalization"]["verification"])
        if phase == "experiment":
            return tools[phase](**view["design"]["inputs"])
        if phase in ("pilot", "measure"):
            return tools[phase](view)
        return policy(phase, view)

    def audit_due(step):
        # The same run and turn draw the same sample after a crash.
        draw = int.from_bytes(sha256(f"{run_id}/{step}".encode()).digest()[:8], "big")
        return audit is not None and draw < audit_rate * 2**64

    def advance(phase, snapshot):
        if not entries:
            append("research", spec["objective"]["question"], spec)
        state = deepcopy(snapshot)
        step = budget - state["remaining"] + 1
        view = _view(state, entries)
        name = view.get("proposal", {}).get("id")
        request = dict(step=step, proposal=name, stage=state["stage"])
        if phase == "experiment":
            request["inputs"] = view["design"]["inputs"]
        elif phase == "verification":
            request["inputs"] = view["formalization"]["verification"]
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
            data = {**request, **_attempt(lambda: call(phase, deepcopy(view)))}
        state["remaining"] -= 1
        if data["error"]:
            if phase in tools:
                _close(state, "deferred", data["error"])
            else:
                state.update(phase="freeze", status="failed", reason=data["error"])
        else:
            sampled = phase == "screen" and audit_due(step)
            try:
                override = _advance(state, view, data["result"], step, sampled, tools)
                if override is not None:
                    data = {**data, "override": override}
            except ValueError as exc:
                state.update(phase="freeze", status="failed", reason=f"{phase}: {exc}")
        # A development run is only useful if we can score, review and select it.
        if state["phase"] == "experiment" and state["remaining"] < 4 + int(audit_due(step + 3)):
            state.update(
                phase="freeze",
                status="exhausted",
                reason="Insufficient calls to evaluate another experiment",
            )
        elif state["remaining"] == 0 and state["phase"] != "freeze":
            state.update(
                phase="freeze", status="exhausted", reason="No calls left for review or selection"
            )
        if saved:
            _require(data["next"] == state["phase"], "Saved route disagrees with review")
        else:
            append(phase, name or phase, {**data, "next": state["phase"]})
        return state

    graph = StateGraph(dict)
    for phase in _PHASES:
        graph.add_node(phase, partial(advance, phase))
        graph.add_conditional_edges(phase, lambda state: state["phase"])
    graph.add_edge(START, "reconnaissance")
    _add_decision(graph, END, entries, append, confirm, lambda s: s["trials"][s["nomination"]])
    initial = dict(
        spec=spec,
        pause=pause,
        phase="reconnaissance",
        remaining=budget,
        stage=None,
        work={},
        facts={},
        queue=[],
        leads=[],
        completed={},
        rejected={},
        deferred={},
        trials={},
        nomination=None,
        status="searching",
        reason="",
    )
    return _drive(
        graph,
        saver,
        database,
        run_id,
        initial,
        entries,
        first="reconnaissance",
        resume=resume,
        limit=budget + 4,
    )

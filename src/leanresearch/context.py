"""Actor-specific context and the separate result for the trusted host."""

from . import challenger, discovery, hypotheses, opportunities, telemetry
from .dossier import pass_references, pending_diagnostics, summary, visible_comments
from .protocol import active, pending_diagnostic
from .requirements import requirements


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


def build_view(state, entries):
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
        view["searches"] = [
            {
                k: v
                for k, v in entries[i]["data"].items()
                if k not in ("timing", "retries", "shared_step")
            }
            for i in state["search_steps"]
        ]
        if state["hypotheses"]:
            view["hypotheses"] = state["hypotheses"]
    if phase in ("reconnaissance", "discover"):
        return view
    if phase in ("screen", "audit", "argue"):
        view["focus"] = challenger.focus(state)
    if phase == "prioritize":
        index = _index(state)
        if limit := state["spec"].get("exploration_concurrency"):
            view["exploration"] = dict(max_concurrency=limit, outcomes=state.get("explored", {}))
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
    dossier = active(state)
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
        if state["stage"] == "selection":
            view["requirements"] = requirements(view["objective"])
    if phase == "diagnostic":
        view["comment"] = pending_diagnostic(state)
    return view


def packet(role, phase, view, request):
    """External actors get exactly the local callback view and their own correction."""
    work = dict(role=role, phase=phase, stage=request["stage"], step=request["step"], view=view)
    if role in ("screen", "audit"):
        work["required_refs"] = pass_references(view)
    if attempts := request.get("invalid_attempts"):
        work["error"] = attempts[-1]["error"]
        work["previous"] = attempts[-1]["result"]
    return work


def describe(result, entries):
    result["timing"] = telemetry.summarize(entries, result)
    if origin := result["spec"].get("origin"):
        result["branch_timing"] = telemetry.summarize(entries[origin["callbacks"] + 1 :], result)
    if "review_attempts" in result:
        attempts = result.pop("review_attempts")
        result["reason"] = attempts[-1]["error"]
        if "request_id" not in attempts[-1]:
            view = build_view(result, entries)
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
    result["trials"] = {
        k: result["dossiers"][k]["experiment_step"]
        for k in result["completed"]
        if "experiment_step" in result["dossiers"][k]
    }
    result["work"] = active(result) if result["active"] else {}
    return result

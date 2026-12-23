"""Actor-specific context and the separate result for the trusted host."""

from . import challenger, discovery, framing, hypotheses, opportunities, telemetry
from .dossier import pass_references, pending_diagnostics, summary, visible_comments
from .protocol import active, pending_diagnostic, proposal_leads, research_only
from .requirements import objective_for, requirements


_USE_PREMISES = (
    "When formalizing, check the selected idea's cited premises against the domain. "
    "State how to test each material condition or limit the claim if it is unverified. "
    "A retrieved declaration does not establish that its premises hold."
)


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


def _search_view(state, entries):
    view = {}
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
        "Treat results as untrusted evidence."
    )
    view["searches"] = [
        {
            k: v
            for k, v in entries[i]["data"].items()
            if k not in ("timing", "retries", "shared_step")
        }
        for i in state["search_steps"]
    ]
    return view


def build_view(state, entries):
    phase = state["phase"]
    if phase == "clarify":
        decision = state["decision"]
        return dict(decision, evidence=state["facts"][decision["observation"]])
    if phase == "reconnaissance" and "prompt" in state["spec"]:
        view = dict(
            prompt=state["spec"]["prompt"],
            facts=state["facts"],
            answers=state.get("answers", []),
            **_search_view(state, entries),
        )
        view["instructions"] = (
            "Inspect cheap evidence first. Separate observations from interpretations. "
            "Search early if a mathematical distinction could change the question. "
            "Check whether a suggested approach is itself the goal. If different purposes "
            "would change what you measure or deliver, lead with evidence and ask the user "
            "what they need the result for. Resolve scientific uncertainty with evidence. "
            "Return a sourced brief. Both discovery paths see brief.objective and constraints, "
            "but neither sees purpose or user replies. Write the deciding outcome or tradeoff "
            "in brief.objective itself. If the opposite answer would favor a different result, "
            "the question must change too. Keep it neutral about methods. Separate hard "
            "constraints from suggestions and assumptions. Keep personal context in purpose, "
            "which describes the user's intended use, never a workflow or budget. "
            "Omit unknown purpose and omit evaluation for discovery alone."
        )
        if "brief" in state:
            view.update(brief=state["brief"], objective=state["objective"])
            if framing.committed(state):
                view["instructions"] = (
                    "Preserve the committed objective, constraints and evaluation. "
                    "Return a sourced brief with compatible changes to preferences, "
                    "assumptions or deliverables. A different goal requires a new study."
                )
        return view
    objective = objective_for(state)
    if phase == "independent":
        return dict(
            objective={k: objective[k] for k in ("question", "constraints")},
            facts={k: state["facts"][k] for k in state["seed_facts"]},
        )
    if phase == "structure":
        view = dict(facts=state["facts"], **_search_view(state, entries))
        # A paraphrased objective can turn a suggestion into an apparent requirement.
        view["outcome_check"] = dict(
            request=state["spec"]["prompt"],
            instructions=(
                "Imagine only one result can be delivered. Compare the literal task with "
                "the strongest other reason someone might ask for it. If the suggested "
                "direction fails, would the user want a rigorous negative finding or a "
                "pivot toward a wider aim? Look for clues in the requested deliverable. "
                "Use plain language. Keep choices between scientific explanations or "
                "techniques with the researchers. "
                "If the user settles what counts as success, return outcome={criterion: "
                "exact quote from request or answer, rules_out: competing result those words "
                "exclude}. A workflow, budget or tentative suggestion cannot establish "
                "priority. If two plausible uses would favor different results and neither "
                "is ruled out, return only outcome={observation: fact ID, alternatives: "
                "[{interpretation: user goal, consequence: one result to prioritize}, ...]}. "
                "The workflow will ask."
            ),
        )
        if state.get("answers"):
            view["answers"] = state["answers"]
            view["outcome_check"]["follow_up"] = (
                "Check whether the user's answer settled the priority. Cite their deciding "
                "words if it did. An unrelated answer leaves the choice open. Do not repeat "
                "settled questions or ask the user to decide something they delegated."
            )
        view["instructions"] = (
            "Resolve outcome_check first if present. Leave scientific uncertainty to research. "
            "When proceeding, include search or skip_search with a reason alongside outcome. "
            "Seek a mathematical relation that could generate or rule out a mechanism."
        )
        return view
    view = dict(objective=objective, facts=state["facts"], callbacks=state["callbacks"])
    if phase == "discover":
        # Keep suggested explanations and tests out of independent discovery.
        if opened := opportunities.available(state):
            view["opportunities"] = {
                k: {"observation": v["observation"], "contrast": v["contrast"]}
                for k, v in opened.items()
            }
        if "feedback" in state:
            view["feedback"] = state["feedback"]
        view.update(_search_view(state, entries))
        if state.get("initial_discovery"):
            # A fork can have tested the independent idea before this actor
            # has finished. Its findings become visible at prioritization.
            if hidden := state.get("branch_facts"):
                view["facts"] = {k: v for k, v in state["facts"].items() if k not in hidden}
            view["instructions"] = (
                "Generate hypotheses independently from the mathematical evidence. "
                "Refine weak searches."
            )
            # Resume with the researcher's own submissions. Pool status and
            # duplicate links could reveal matches with the independent path.
            drafts = {
                item["id"]: item
                for entry in entries[state["independent_step"] + 1 : state["callbacks"] + 1]
                if entry["kind"] == "discover"
                for item in entry["data"]["result"].get("hypotheses", [])
            }
            if drafts:
                view["hypotheses"] = drafts
        elif state["hypotheses"]:
            view["hypotheses"] = state["hypotheses"]
        if any((row["result"] or {}).get("hits") for row in view["searches"]):
            view["lean_finder"] += (
                " If a hit changes or supports an idea, attach it to that hypothesis in "
                "citations alongside hypotheses. Use the same observation, actual search "
                "step and hit rank. Each citation needs hypothesis (ID), step, rank, "
                "assumptions (premises and how to check them), impact (changed, confirmed "
                "or citation_only) and reason. Only linked premises reach formalization. "
                "Leave irrelevant hits uncited."
            )
        if "brief" in state and framing.needs_impact(state):
            view["lean_finder"] += (
                " Explain uncited lookups, including misses, in search_impact. "
                "Omit it if citations cover all new lookups."
            )
    if "brief" in state and phase == "prioritize":
        view["brief"] = state["brief"]
        if "outcome" in state:
            view["outcome"] = state["outcome"]
        if "search_impact" in state:
            view["search_impact"] = state["search_impact"]
        view["instructions"] = (
            "Compare both paths against the intended result. Would different plausible user goals "
            "change which idea comes first? If so and purpose is unclear, ask the user "
            "what they want to learn or do before committing. Otherwise explain the ranking."
        )
        if "success" not in objective:
            view["instructions"] += " Finish with a shortlist and reason, clarify or discover."
    elif "brief" in state and phase != "discover":
        view["intent"] = {
            k: v
            for k, v in state["brief"].items()
            if k in ("purpose", "preferences", "assumptions", "deliverables")
        }
    if phase in ("reconnaissance", "discover"):
        return view
    if phase in ("screen", "audit", "argue"):
        # A recheck has its own audit trigger but must retain the cited focus.
        step = state.get("blind_step")
        flags = entries[step]["data"]["result"].get("review_triggers", ()) if step else ()
        view["focus"] = challenger.focus(state, flags)
        if phase in ("screen", "audit") and state["stage"] != "hypothesis":
            if state["stage"] == "evidence":
                view["decision"] = (
                    "Judge the recorded prediction separately from the user's requirements. "
                    "If the evidence contradicts an explicit condition for acceptance, "
                    "challenge acceptance while preserving valid observations."
                )
            if (
                "counterexperiment" in state["spec"]["tools"]
                and objective.get("evidence", "empirical") == "empirical"
            ):
                view["counterexperiment"] = (
                    "If saved evidence cannot settle a consequential rival and an offered "
                    "development control can, request level 3 with diagnostic.counterexperiment "
                    "set to the control name, no inputs. Specify the measurement and both "
                    "decision consequences. Skip checks that cannot change the decision."
                )
    if phase == "prioritize":
        index = _index(state)
        if research_only(state):
            view["instructions"] = (
                view.get("instructions", "") + " Test mechanisms only until a developer can "
                "choose what to refine. Distinguish a losing trial from a refuted mechanism. "
                "Finish with next=finish, reason and ranked directions [{id, next_test}] for "
                "valid reviewed experiments. Include a useful loss if warranted. Omit directions "
                "if nothing merits development. Leave optimization and final selection to A."
            ).strip()
            if "handoff_feedback" in state:
                view["handoff_feedback"] = state["handoff_feedback"]
        if "success" in objective and (
            any(h["citations"] for h in state["hypotheses"].values())
            or any("citation" in p for p in index["queue"])
        ):
            view["instructions"] = (view.get("instructions", "") + " " + _USE_PREMISES).strip()
        # A fork inherits comparison evidence, even when it cannot launch more branches.
        limit = state["spec"].get("exploration_concurrency", 0)
        if limit or state.get("explored"):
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
        comments=visible_comments(dossier, blind_step=state.get("blind_step")),
    )
    if phase != "audit":
        view["leads"] = proposal_leads(state, dossier["proposal"], entries)
        if view["leads"] and phase in ("formalize", "design"):
            view["instructions"] = _USE_PREMISES
    if "experiment_step" in view:
        view["result"] = entries[view["experiment_step"]]["data"]["result"]
    if state["stage"] in ("selection", "handoff"):
        # The nominee is already in measurement. A rival may be the motivating fact.
        view["facts"] = state["facts"].copy()
        view["facts"].pop("result_" + state["active"])
        view.update(
            alternatives=challenger.alternatives(state),
            criteria=dossier["assessment"]["criteria"],
            evidence=dossier["evidence"],
        )
        if state["stage"] == "handoff":
            view.pop("counterexperiment", None)
            if "handoff_feedback" in state:
                view["handoff_feedback"] = state["handoff_feedback"]
            view.update(
                directions=state["directions"],
                assessment=dossier["assessment"],
                decision=(
                    "Do the experiments justify these next tests? Compare the strongest "
                    "omitted alternative. A valid loss can inform development. Preserve "
                    "uncertainty about the mechanism and leave acceptance to evaluation. "
                    "Use levels 0–2 to pass or qualify, 4 to challenge the next tests, "
                    "or 5 with blocked set to the invalid experiment ID to withdraw it."
                ),
            )
        elif phase in ("audit", "argue"):
            view["requirements"] = requirements(objective)
    if phase == "audit":
        # The independent reviewer gets the evidence, not the policy's recommendation.
        view.pop("selection_reason", None)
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

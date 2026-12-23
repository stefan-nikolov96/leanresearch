"""Research transitions without callbacks, storage or LangGraph."""

from copy import deepcopy

from . import challenger, framing, hypotheses, opportunities
from .criteria import evaluate_criteria, finite_number
from .dossier import (
    _text,
    acknowledge,
    answer_concerns,
    assessment,
    comment,
    diagnostic_tool,
    fields as _fields,
    new_dossier,
    repair,
    require as _require,
    result_digest,
    review_level,
    unresolved,
    validate_pass,
)
from .requirements import (
    direct_measurement,
    matches_claim,
    objective_for,
    validate_selection,
    verification_error,
)


PHASES = (
    "reconnaissance",
    "clarify",
    "structure",
    "independent",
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


def active(state):
    return state["dossiers"][state["active"]]


def _screen(state, stage):
    state.update(phase="screen", stage=stage)
    if stage == "selection":
        state.update(phase="audit", triggers=["nomination"])
    active(state).pop("pilot", None)
    active(state).pop("concern", None)


def _withdraw(state):
    """A reopened score can no longer motivate another proposal or win selection."""
    invalid = ["result_" + state["active"]]
    while invalid:
        fact = invalid.pop()
        opportunities.withdraw(state, fact)
        hypotheses.withdraw(state, fact)
        if fact not in state["facts"]:
            continue
        imported = state.get("branch_facts", {})
        imported.pop(fact, None)
        invalid.extend(key for key in imported if state["facts"][key]["observation"] == fact)
        explored = state.get("explored", {})
        for key in list(explored):
            proposal = state["hypotheses"].get(key) or state["dossiers"][key]["proposal"]
            if proposal["observation"] == fact:
                del explored[key]
        del state["facts"][fact]
        for name, dossier in state["dossiers"].items():
            if dossier["proposal"]["observation"] != fact:
                continue
            if dossier["status"] in ("queued", "completed"):
                dossier.update(status="deferred", decision=f"Withdrawn observation {fact}")
                dossier["assessment"]["eligible"] = False
                invalid.append("result_" + name)


def retire_searches(state, entries, withdrawn):
    """Keep earlier searches in the journal when a measurement loses its validity."""
    retired = {
        step
        for step in state["search_steps"]
        if entries[step]["data"]["inputs"]["observation"] in withdrawn
    }
    if not retired:
        return
    state["search_steps"] = [step for step in state["search_steps"] if step not in retired]
    state["leads"] = [
        lead
        for lead in state["leads"]
        if not (
            isinstance(lead, dict)
            and {"hit", "proposal", "source_query"} <= lead.keys()
            and type(lead.get("step")) is int
            and lead["step"] in retired
        )
    ]
    # A general impact note summarizes one batch, ending when discovery returns to ranking.
    if "search_impact" in state and not any(
        row["kind"] == "discover" and row["data"]["next"] == "prioritize"
        for row in entries[max(retired) + 1 : state["impact_step"]]
    ):
        state.pop("search_impact")


def _close(state, outcome, evidence):
    dossier = active(state)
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
    work = active(state)
    if stage == "evidence":
        work["assessment"] = assessment(valid=False)
    comment(work, stage, step, 5, dict(concern=concern, refs=[ref]))
    work["concern"] = concern
    state.update(phase="argue", stage=stage)
    return dict(verdict="CHALLENGE", concern=concern)


def _schedule_diagnostic(state, stage, tools):
    """At most one secondary observation per stage, after primary measurement."""
    scheduled = False
    for request in unresolved(active(state)):
        if request["stage"] != stage or request.get("diagnostic_status") != "pending":
            continue
        if diagnostic_tool(request) not in tools:
            request["diagnostic_status"] = "unavailable"
        elif scheduled:
            request["diagnostic_status"] = "skipped"
        else:
            state.update(phase="diagnostic", stage=stage)
            scheduled = True
    return scheduled


def pending_diagnostic(state):
    return next(
        c
        for c in unresolved(active(state))
        if c["stage"] == state["stage"] and c.get("diagnostic_status") == "pending"
    )


def _finish_diagnostic(state, result, error, step):
    dossier = active(state)
    request = pending_diagnostic(state)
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
    dossier = active(state)
    stage = state["stage"]
    kind = view["objective"].get("evidence", "empirical")
    if stage == "selection":
        answer_concerns(dossier, view, response.get("responses", []))
        validate_selection(dict(view, comments=dossier["comments"]), response)
        dossier["selection_review"] = response
        _freeze(state, state["active"], dossier["selection_reason"])
    elif stage == "evidence":
        score = dossier["measurement"]
        checks = evaluate_criteria(view["objective"].get("criteria", []), score)
        passed = (
            score["meets_rule"] if kind == "empirical" else response["prediction"] == "supported"
        )
        dossier["assessment"] = dict(
            valid=True,
            prediction=response["prediction"],
            eligible=passed and all(c["passed"] for c in checks),
            criteria=checks,
        )
        dossier["evidence"] = {key: response[key] for key in ("check", "refs")}
        dossier["evidence_digest"] = result_digest(response)
        if not _schedule_diagnostic(state, stage, tools):
            _close(state, "completed", dossier["measurement"])
    else:
        if stage in ("hypothesis", "plan") and "family" in dossier["formalization"]:
            family = dossier["formalization"]["family"]
            if family not in state["reviewed_families"]:
                state["reviewed_families"].append(family)
        dossier.pop("pilot", None)
        dossier.pop("concern", None)
        if stage == "hypothesis" and kind != "empirical":
            dossier["measurement"] = direct_measurement(dossier["verification"])
            _screen(state, "evidence")
        else:
            state.update(phase=_AFTER_PASS[stage], stage=None)


def _review(state, view, response, step, tools, run_id):
    level = review_level(view, response)
    stage = state["stage"]
    dossier = active(state)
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
    dossier = active(state)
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
        _require(
            route == "formalize" or view["objective"].get("evidence", "empirical") == "empirical",
            "Repair a proof or computation by formalizing it again",
        )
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
    attempt = next((s for s in searches if s.get("step") == step), None)
    _require(
        attempt and type(attempt["step"]) is int and attempt.get("error") is None,
        "Cite a successful search",
    )
    request, result = attempt.get("inputs"), attempt.get("result")
    _require(
        isinstance(request, dict)
        and request.get("observation") == item["observation"]
        and request.get("hypothesis", item["id"]) == item["id"]
        and _text(request.get("query"))
        and isinstance(result, dict)
        and result.get("query") == request["query"].strip()
        and "version" in result
        and isinstance(result.get("hits"), list),
        "The citation must match the search, observation and hypothesis",
    )
    _require(1 <= rank <= len(result["hits"]), "Missing Lean Finder citation hit")
    hit = result["hits"][rank - 1]
    _require(
        isinstance(hit, dict) and type(hit.get("rank")) is int and hit["rank"] == rank,
        "Incompatible citation rank",
    )
    return dict(
        proposal=item["id"],
        step=step,
        source_query=result["query"],
        version=result["version"],
        hit=hit,
        assumptions=cite["assumptions"],
        impact=cite["impact"],
        reason=cite["reason"],
    )


def proposal_leads(state, proposal, entries):
    """Rebuild the selected leads from their sources, never from free-form notes."""
    leads = []
    for cite in hypotheses.citations(state, proposal):
        source = proposal["id"] if "citation" in proposal else cite["hypothesis"]
        entry = entries[cite["step"]]
        _require(entry["kind"] == "search", "Missing citation source")
        item = dict(id=source, observation=proposal["observation"], citation=cite)
        lead = _resolve_citation(item, [entry["data"]])
        if source != proposal["id"]:
            lead.update(proposal=proposal["id"], cited_as=source)
        _require(lead in state["leads"], "Incompatible citation hit")
        leads.append(lead)
    return leads


def _requests(state, searches, *, facts=None):
    if facts is None:
        facts = state["facts"]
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
        _require(request["observation"] in facts, "Search needs a known observation")
        if "hypothesis" in request:
            _fields(request, "hypothesis")
            item = hypotheses.search_target(state, request["hypothesis"])
            _require(
                item and item["observation"] == request["observation"],
                "Search needs a matching untested hypothesis",
            )
        if request not in unique:
            unique.append(request)
    return unique


def _discover(state, view, response, step):
    if "brief" in state:
        _require("hypotheses" in response or "search" in response, "Supply hypotheses or a search")
    if "hypotheses" in response or "citations" in response or "search" in response:
        _require("proposals" not in response, "Keep discovery separate from direct proposals")
        leads = response.get("leads", [])
        citations = response.get("citations", [])
        _require(
            isinstance(leads, list) and isinstance(citations, list), "Expected lists of sources"
        )
        opportunities.record(state, response, step, facts=view["facts"])
        hypotheses.add(state, view, response, step)
        for cite in citations:
            _require(isinstance(cite, dict), "Expected a hypothesis citation")
            _fields(cite, "hypothesis")
            name = cite["hypothesis"]
            item = hypotheses.search_target(state, name, attach=True)
            _require(item, "Cite an untested hypothesis")
            source = state["hypotheses"][name]
            lead = _resolve_citation(dict(source, citation=cite), view["searches"])
            if item["id"] != name:
                lead.update(proposal=item["id"], cited_as=name)
            item["citations"].append(cite)
            state["leads"].append(lead)
        state["leads"].extend(leads)
        if "search" in response:
            state.update(
                phase="search", searches=_requests(state, response["search"], facts=view["facts"])
            )
        else:
            if "brief" in state:
                framing.record_impact(state, response, step)
                state.pop("initial_discovery", None)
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
        _require("citations" not in item, "Use a single citation on a direct proposal")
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


def _explore(state, view, response, step):
    """Validate every assignment against the same decision before starting any child."""
    _require("exploration_concurrency" in state["spec"], "Exploration is disabled")
    _require(
        response.keys() <= {"explore", "reason", "comparison", "diagnostic_impacts"},
        "Choose one action or explore alternatives",
    )
    options = response["explore"]
    _require(isinstance(options, list) and len(options) >= 2, "Explore at least two alternatives")
    choices = {}
    for item in options:
        _require(
            isinstance(item, dict)
            and item.keys() <= {"next", "reason", "falsifier", "formalization", "design"},
            "Supply a candidate choice for each branch",
        )
        _fields(item, "next")
        name = item["next"]
        _require(
            name not in ("finish", "discover") and name not in choices,
            "Explore distinct research candidates",
        )
        _require(name not in state.get("explored", {}), "Candidate already explored")
        choice = {"reason": response["reason"], **item}
        if "comparison" in response:
            choice["comparison"] = response["comparison"]
        if name in state["hypotheses"]:
            _require(
                not state["shortlist"] or name in state["shortlist"] or view["changes"],
                "Reconsider priorities only after new evidence",
            )
            choice["shortlist"] = [name]
        # A child chooses only its assigned alternative. Diagnostic impacts have
        # already been acknowledged by the parent at this priority decision.
        trial = deepcopy(state)
        trial["shortlist"] = []
        _choose(trial, view, choice, step + 1)
        choices[name] = choice
    state.update(status="paused", exploration=list(choices.values()))


def research_only(state):
    objective = objective_for(state)
    return (
        state["spec"].get("research_only", False)
        and "success" in objective
        and objective.get("evidence", "empirical") == "empirical"
    )


def _handoff(state, response):
    """Review the proposed next experiments, without choosing a winner."""
    _require(
        research_only(state)
        and response.get("next") == "finish"
        and response.keys() <= {"next", "reason", "directions", "comparison", "diagnostic_impacts"},
        "Finish research with directions only, separate from nomination",
    )
    directions = response["directions"]
    _require(isinstance(directions, list) and directions, "Supply ranked research directions")
    seen = set()
    for row in directions:
        _require(
            isinstance(row, dict) and row.keys() == {"id", "next_test"}, "Use id and next_test"
        )
        _fields(row, "id", "next_test")
        name = row["id"]
        work = state["dossiers"].get(name)
        _require(name not in seen, "Supply distinct research directions")
        _require(
            work
            and work["status"] == "completed"
            and work["assessment"]["valid"]
            and "experiment_step" in work
            and "evidence" in work,
            "Each direction needs a valid reviewed experiment",
        )
        seen.add(name)
    challenger.validate_submission(response)
    state.update(
        directions=directions,
        reason=response["reason"],
        active=directions[0]["id"],
        phase="audit",
        stage="handoff",
        triggers=["handoff"],
    )


def _review_handoff(state, view, response):
    level = review_level(view, response)
    _require(level in (0, 1, 2, 4, 5), "Approve, qualify or challenge the research handoff")
    state.pop("triggers")
    if level >= 4:
        directions = state.pop("directions")
        state["handoff_feedback"] = dict(concern=response["concern"], directions=directions)
        if level == 5:
            names = [row["id"] for row in directions]
            blocked = response.get("blocked", names[0] if len(names) == 1 else None)
            _require(blocked in names, "Identify the invalid experiment with blocked")
            state["active"] = blocked
            active(state)["assessment"] = assessment(valid=False)
            _close(state, "rejected", response["concern"])
        state.update(phase="prioritize", active=None, stage=None, reason="")
        return
    _freeze(state, None, state["reason"])
    state.update(status="handoff", handoff_review=response)


def _prioritize(state, view, response, step):
    _fields(response, "reason")
    opportunities.compare(view, response)
    acknowledge(
        state["dossiers"], view["pending_diagnostics"], response.get("diagnostic_impacts", {})
    )
    if "directions" in response:
        return _handoff(state, response)
    if research_only(state):
        _require(response.get("nomination") is None, "Hand off research directions, not a nominee")
    if "brief" in state:
        if response.get("next") == "clarify":
            _require(
                response.keys()
                <= {"next", "reason", "clarify", "comparison", "diagnostic_impacts"},
                "Separate clarification from candidate selection",
            )
            return framing.ask(state, response.get("clarify"))
        if "success" not in view["objective"]:
            _require(
                "explore" not in response and response.get("next") in ("finish", "discover"),
                "Discovery alone cannot run or nominate candidates",
            )
            if response["next"] == "finish":
                framing.retain(state, response, step)
                return _freeze(state, None, response["reason"])
    if "explore" in response:
        return _explore(state, view, response, step)
    _choose(state, view, response, step)


def _choose(state, view, response, step):
    _fields(response, "next", "reason")
    name = response["next"]
    if name in ("finish", "discover"):
        _require(
            "formalization" not in response and "design" not in response,
            "Attach a claim only to a candidate choice",
        )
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
            "Only an eligible experiment or checked result meeting all precommitted criteria can be nominated",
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
        if "formalization" in response:
            _formalize(state, response["formalization"], state["spec"]["tools"])
        if "design" in response:
            _require("formalization" in response, "An inline design needs its claim")
            _require(state["phase"] != "verification", "Verify before submitting a separate design")
            active(state)["combined_plan"] = True
            _design(state, response["design"])


def _formalize(state, claim, tools):
    _require(isinstance(claim, dict), "Supply a formalization record")
    challenger.validate_submission(claim)
    _fields(claim, "domain", "claim")
    if "family" in claim:
        _fields(claim, "family")
    if objective_for(state).get("evidence", "empirical") != "empirical":
        _require("verification" in claim, "A proof or computation requires verification")
        _fields(claim, "model", "assumptions", "replay")
    else:
        _fields(claim, *(key for key in ("model", "assumptions") if key in claim))
    active(state)["formalization"] = claim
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
    if "replay" in design:
        _fields(design, "replay")
    _require(isinstance(design.get("inputs"), dict), "Supply experiment inputs")
    work = active(state)
    work["design"] = design
    _screen(state, "plan" if work.get("combined_plan") else "experiment")


def _metric_case(state, response, objective):
    if "metric_case" in response or "metric_bound" in objective:
        case = response.get("metric_case")
        _require(isinstance(case, dict), "Explain the objective in metric_case")
        _fields(case, "why", "blind_spot", "alternative")
        state["metric_case"] = case


def _advance(state, view, response, step, tools, run_id):
    phase = state["phase"]
    work = active(state) if state["active"] else None
    _require(isinstance(response, dict), f"{phase} must return a record")
    if phase in ("reconnaissance", "independent", "discover", "measure", "argue"):
        challenger.validate_submission(response)
    if phase == "reconnaissance" and "prompt" in state["spec"]:
        framing.observe(state, response)
        if "search" in response:
            state.update(
                phase="search", searches=_requests(state, response["search"]), after_search=phase
            )
        elif "clarify" in response:
            framing.ask(state, response["clarify"])
        else:
            framing.resolve(state, response, step, view["searches"])
            _metric_case(state, response, state["objective"])
    elif phase == "clarify":
        framing.answer(state, response, step)
    elif phase == "structure":
        framing.structure(state, response)
        if state["phase"] == "structure":
            state.update(
                phase="search",
                searches=_requests(state, response["search"]),
                after_search="independent",
            )
    elif phase == "independent":
        if response.keys() == {"abstain"}:
            _fields(response, "abstain")
            return _freeze(state, None, response["abstain"])
        _require(
            response.keys() == {"hypotheses"} and response["hypotheses"],
            "Supply independent hypotheses or explain why you abstain",
        )
        hypotheses.add(state, view, response, step)
        state.update(phase="discover", initial_discovery=True)
    elif phase == "reconnaissance":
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
        _metric_case(state, response, view["objective"])
        state.update(facts=facts, interpretations=priors)
        opportunities.record(state, response, step)
        state["phase"] = "discover"
    elif phase == "discover":
        _discover(state, view, response, step)
    elif phase == "prioritize":
        _prioritize(state, view, response, step)
    elif phase == "formalize":
        _formalize(state, response, tools)
    elif phase == "verification":
        _fields(response, "status")
        work.update(verification=response, verification_step=step)
        kind = view["objective"].get("evidence", "empirical")
        status = response["status"]
        if status == "unknown":
            if kind != "empirical":
                _close(state, "deferred", "Required verification returned unknown")
                return
        elif error := verification_error(work["formalization"], response, kind):
            if not matches_claim(work["formalization"], response):
                # The raw response belongs only to its own statement in the journal.
                work["verification"] = dict(status="mismatch")
            return _block(state, "hypothesis", step, error, "verification.status")
        _screen(state, "hypothesis")
    elif phase == "audit" and state["stage"] == "handoff":
        _review_handoff(state, view, response)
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
        work.update(experiment_step=step, result_digest=result_digest(response))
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


def initial_state(spec, pause):
    return dict(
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


def apply_response(state, view, data, run_id):
    """Update a working copy. A rejected transition can be discarded in full."""
    phase, step, name = state["phase"], data["step"], data["proposal"]
    tools = state["spec"]["tools"]
    state["callbacks"] = step
    if name:
        active(state)["steps"].append(step)
    if phase == "search":
        # Keep full responses in the journal. Empty hits and failures can guide refinement.
        state["search_steps"].append(step)
        state["searches"].pop(0)
        if not state["searches"]:
            state.pop("searches")
            state["phase"] = state.pop("after_search", "discover")
    elif phase == "diagnostic":
        _finish_diagnostic(state, data["result"], data["error"], step)
    elif data["error"]:
        if phase in tools:
            _close(state, "deferred", data["error"])
        else:
            state.update(phase="freeze", status="failed", reason=data["error"])
    else:
        override = _advance(state, view, data["result"], step, tools, run_id)
        if override is not None:
            data["override"] = override
        if phase in ("screen", "audit") and view["stage"] in ("evidence", "selection"):
            outcome = state["dossiers"][name]["assessment"]
            if outcome["valid"] is not None:
                data["assessment"] = outcome
    if "target" in state and state["phase"] in ("prioritize", "discover"):
        # A repair can return to discovery. Only the parent chooses another candidate.
        _freeze(state, None, "Exploration finished")

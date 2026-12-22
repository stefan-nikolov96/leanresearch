"""Resolve a raw request before spending effort on hypotheses or tests."""

from .dossier import _text, fields, require
from .journal import _evidence_json
from .requirements import required_tools, study_objective


def ask(state, decision):
    require(isinstance(decision, dict), "Supply a consequential decision")
    fields(decision, "subject", "question", "observation")
    require(
        decision.keys()
        == {"subject", "question", "observation", "alternatives", "impact", "resolution_source"}
        and decision["impact"] == "high"
        and decision["resolution_source"] == "user"
        and decision["observation"] in state["facts"],
        "Ask only about a consequential user choice grounded in a known observation",
    )
    options = decision["alternatives"]
    require(isinstance(options, list) and len(options) >= 2, "Show at least two alternatives")
    for option in options:
        require(
            isinstance(option, dict) and option.keys() == {"interpretation", "consequence"},
            "Explain how each interpretation changes the work",
        )
        fields(option, "interpretation", "consequence")
    for key in ("interpretation", "consequence"):
        require(
            len({o[key].strip().casefold() for o in options}) == len(options),
            "Distinguish the alternatives and their consequences",
        )
    state.update(phase="clarify", decision=decision)


def answer(state, response, step):
    fields(response, "answer")
    require(response.keys() == {"answer"}, "Supply only the user's answer")
    decision = state.pop("decision")
    state.setdefault("answers", []).append(dict(step=step, **decision, **response))
    state["phase"] = "reconnaissance"


def observe(state, response):
    facts = response.get("facts", {})
    require(
        isinstance(facts, dict)
        and (facts or state["facts"])
        and all(
            _text(k)
            and "." not in k
            and not k.startswith("result_")
            and _text(v)
            and state["facts"].get(k, v) == v
            for k, v in facts.items()
        ),
        "Supply named observations without overwriting prior evidence",
    )
    # Only observations recorded before any retrieval or human input seed the blind path.
    state.setdefault("seed_facts", list(state["facts"] or facts))
    state["facts"].update(facts)
    priors = response.get("interpretations", state.get("interpretations", []))
    require(isinstance(priors, list) and all(map(_text, priors)), "List interpretations separately")
    state["interpretations"] = priors
    actions = response.keys() & {"search", "clarify", "brief"}
    require(len(actions) == 1, "Choose search, clarify or brief")
    allowed = {"facts", "interpretations", *actions}
    if "brief" in actions:
        allowed.update(("evaluation", "metric_case", "proceed_because"))
    require(response.keys() <= allowed, "Unexpected reconnaissance fields")


def _sources(state, brief):
    lists = {"preferences", "suggestions", "deliverables", "assumptions"}
    require(
        isinstance(brief, dict)
        and brief.keys() <= {"objective", "constraints", "purpose", "sources", *lists},
        "Supply a research brief",
    )
    fields(brief, "objective", "constraints")
    if "purpose" in brief:
        fields(brief, "purpose")
    for key in brief.keys() & lists:
        require(
            isinstance(brief[key], list) and all(map(_text, brief[key])), f"List {key} separately"
        )
    sources = brief.get("sources")
    known = {
        "prompt",
        "assumption",
        *("facts." + k for k in state["facts"]),
        *(f"answer.{row['step']}" for row in state.get("answers", [])),
    }
    require(
        isinstance(sources, dict)
        and sources.keys() == brief.keys() - {"sources"}
        and all(_text(v) and v in known for v in sources.values()),
        "Cite a prompt, fact, user answer or explicit assumption for every brief field",
    )

    if "purpose" in brief:
        source = sources["purpose"]
        require(
            source == "prompt" or source.startswith("answer."), "Only the user can supply a purpose"
        )
    if answers := state.get("answers"):
        require(
            f"answer.{answers[-1]['step']}" in sources.values(),
            "Cite the latest answer in the field it informs",
        )


def _objective(response):
    brief = response["brief"]
    if "evaluation" not in response:
        return dict(question=brief["objective"], constraints=brief["constraints"])
    evaluation = response["evaluation"]
    require(
        isinstance(evaluation, dict) and not evaluation.keys() & {"objective", "constraints"},
        "Supply acceptance and evidence rules separately from the brief",
    )
    return study_objective(
        dict(objective=brief["objective"], constraints=brief["constraints"], **evaluation), None
    )


def committed(state):
    return bool(state["dossiers"] or state.get("branch_facts") or state.get("explored"))


def resolve(state, response, step, searches):
    brief = response["brief"]
    _sources(state, brief)
    objective = _objective(response)
    if "evaluation" in response:
        require(
            required_tools(objective).issubset(state["spec"]["tools"]),
            "Register the tools required by this evaluation before starting",
        )
    if _evidence_json(objective) != _evidence_json(state.get("objective")):
        require(
            not committed(state),
            "Start a new study to change a committed objective or evaluation",
        )
        state.pop("metric_case", None)
    # The original pool remains in the journal if the question itself changes.
    if state["hypotheses"] and any(
        objective[k] != state["objective"][k] for k in ("question", "constraints")
    ):
        state.update(hypotheses={}, shortlist=[], opportunities={}, leads=[], ranked_at=step)
        state.pop("search_impact", None)
        # A reused ID cannot inherit a discarded idea's targeted evidence.
        # Keep general lookups and their existing impact cutoff.
        state["search_steps"] = [s["step"] for s in searches if "hypothesis" not in s["inputs"]]
    if not state["hypotheses"]:
        phase = "structure"
    elif needs_impact(state):
        phase = "discover"
    else:
        phase = "prioritize"
    state.update(brief=brief, brief_step=step, objective=objective, phase=phase)
    state.pop("outcome", None)


def _decision(response):
    if "clarify" in response:
        return response["clarify"]
    outcome = response.get("outcome")
    if isinstance(outcome, dict) and outcome.keys() == {"observation", "alternatives"}:
        return dict(
            subject="purpose",
            question="What would make this investigation useful to you?",
            impact="high",
            resolution_source="user",
            **outcome,
        )


def structure(state, response):
    """Stop before narrowing the question if the desired outcomes conflict."""
    action = response.keys() - {"outcome"}
    if action == {"clarify"}:
        require("outcome" not in response, "Return a single decision")
        ask(state, response["clarify"])
        return
    outcome = response.get("outcome")
    require(
        isinstance(outcome, dict),
        "Compare the final results in outcome before choosing a direction",
    )
    if outcome.keys() == {"observation", "alternatives"}:
        require(action in (set(), {"search"}, {"skip_search"}), "Unexpected structure fields")
        ask(state, _decision(response))
        return
    require(
        outcome.keys() == {"criterion", "rules_out"},
        "Quote the user's criterion and explain what it rules out, or give alternatives",
    )
    fields(outcome, "criterion", "rules_out")
    quote = outcome["criterion"]
    sources = [state["spec"]["prompt"], *(row["answer"] for row in state.get("answers", []))]
    require(
        any(c.isalnum() for c in quote)
        and any(quote in text for text in sources)
        and quote.strip().casefold() != outcome["rules_out"].strip().casefold(),
        "Quote the user's deciding words and name the result they rule out",
    )
    state["outcome"] = outcome
    require(action in ({"search"}, {"skip_search"}), "Request a search or explain skip_search")
    if "skip_search" in action:
        fields(response, "skip_search")
        state["phase"] = "independent"


def needs_impact(state):
    return state["search_steps"] and state["search_steps"][-1] > state.get("impact_step", 0)


def record_impact(state, response, step):
    """A cited reason already explains that lookup. Still account for misses."""
    if not needs_impact(state):
        return
    if "search_impact" in response:
        fields(response, "search_impact")
        state["search_impact"] = response["search_impact"]
    else:
        cited = {
            cite["step"]
            for item in state["hypotheses"].values()
            for cite in item["citations"]
        }
        pending = {i for i in state["search_steps"] if i > state.get("impact_step", 0)}
        require(pending <= cited, "Explain uncited searches in search_impact")
        state.pop("search_impact", None)
    state["impact_step"] = step


def check_record(state, entries):
    """The exported contract must be the one recorded at intake."""
    event = entries[state["brief_step"]]
    result = event["data"].get("result")
    require(
        event["kind"] == "reconnaissance"
        and isinstance(result, dict)
        and result.get("brief") == state["brief"]
        and _evidence_json(_objective(result)) == _evidence_json(state["objective"]),
        "Missing or incompatible research brief",
    )
    for record in state.get("answers", []):
        step = record["step"]
        event = entries[step]
        request = entries[step - 1]["data"].get("result")
        decision = {k: v for k, v in record.items() if k not in ("step", "answer")}
        require(
            isinstance(request, dict)
            and _decision(request) == decision
            and event["kind"] == "clarify"
            and event["data"].get("result") == {"answer": record["answer"]},
            "Missing or incompatible user answer",
        )


def retain(state, response, step):
    names = response.get("shortlist")
    require(
        response.keys() <= {"next", "reason", "shortlist", "comparison"}
        and isinstance(names, list)
        and names
        and all(
            _text(k)
            and k in state["hypotheses"]
            and state["hypotheses"][k]["status"] in ("available", "parked")
            for k in names
        )
        and len(set(names)) == len(names),
        "Finish discovery with a distinct shortlist of available hypotheses and no nomination",
    )
    state.update(shortlist=names, ranked_at=step)

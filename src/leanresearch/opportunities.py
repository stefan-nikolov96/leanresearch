"""Sourced observations that may warrant a proposal in this investigation."""

from .dossier import _text, fields, require


def record(state, response, step, *, facts=None):
    """Keep provenance in the journal. Only reviewed facts can reach discovery."""
    rows = response.get("opportunities", [])
    require(isinstance(rows, list), "Expected a list of opportunities")
    sources = set(state["facts"] if facts is None else facts)
    phase, name = state["phase"], state["active"]
    if name and (phase == "measure" or "measurement" in state["dossiers"][name]):
        sources.add("result_" + name)
    additions = {}
    for item in rows:
        require(isinstance(item, dict), "Invalid opportunity")
        fields(item, "id", "observation", "contrast", "test")
        key = item["id"]
        require(
            "." not in key and key not in state["opportunities"] and key not in additions,
            "Invalid or duplicate opportunity ID",
        )
        require(item["observation"] in sources, "Opportunity needs a known observation")
        additions[key] = dict(
            observation=item["observation"],
            contrast=item["contrast"],
            test=item["test"],
            status="open",
            step=step,
            phase=phase,
        )
    state["opportunities"].update(additions)


def reconsider(state, objection, test, step):
    """Only an accepted objection can link an opportunity to a dossier comment."""
    source = state["active"]
    key = f"review_{objection['id']}"
    item = dict(id=key, observation="result_" + source, contrast=objection["concern"], test=test)
    record(state, {"opportunities": [item]}, step)
    state["opportunities"][key].update(source=source, objection_id=objection["id"])


def follow_up(state, response):
    """Give targeted discovery just the selected rival and the researcher's approved test."""
    key = response.get("comparison", {}).get("opportunity")
    item = available(state).get(key)
    if not item or "objection_id" not in item:
        return None
    notes = state["dossiers"][item["source"]]["comments"]
    note = next(c for c in notes if c["id"] == item["objection_id"])
    challenge = note["challenge"]
    return dict(
        opportunity=key,
        objection_id=note["id"],
        test=item["test"],
        **{k: challenge[k] for k in ("kind", "alternative", "prediction", "why_now")},
    )


def available(state):
    return {
        key: item
        for key, item in state["opportunities"].items()
        if item["status"] == "open" and item["observation"] in state["facts"]
    }


def withdraw(state, fact):
    for item in state["opportunities"].values():
        if item["observation"] == fact:
            item["status"] = "withdrawn"


def promote(state, proposals):
    """Bind each selected observation to its first dossier, after validating the batch."""
    pending = available(state)
    links = {}
    for proposal in proposals:
        if "opportunity" not in proposal:
            continue
        key = proposal["opportunity"]
        require(_text(key) and key in pending and key not in links, "Select an open opportunity")
        require(
            pending[key]["observation"] == proposal["observation"],
            "Proposal must cite the opportunity's observation",
        )
        links[key] = proposal["id"]
    for key, name in links.items():
        pending[key].update(status="promoted", proposal=name)


def compare(view, response):
    if not view["opportunities"] and "comparison" not in response:
        return
    comparison = response.get("comparison")
    require(isinstance(comparison, dict), "Compare the strongest open opportunity")
    fields(comparison, "opportunity", "reason")
    require(comparison["opportunity"] in view["opportunities"], "Compare an open opportunity")

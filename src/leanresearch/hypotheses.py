"""Preserve alternatives, rank when needed and commit only one proposal at a time."""

from .dossier import _text, fields, new_dossier, require


def _signature(item):
    # Only collapse literal repetitions. The policy judges scientific equivalence.
    return (
        item["observation"],
        *(" ".join(item[k].casefold().split()) for k in ("mechanism", "prediction")),
    )


def add(state, view, response, step):
    rows = response.get("hypotheses", [])
    require(isinstance(rows, list), "Expected a hypothesis list")
    pool = state["hypotheses"]
    used = set(pool) | set(state["dossiers"]) | {"discover", "finish"}
    if "prompt" in state["spec"]:
        used.add("clarify")
    signatures = {
        _signature(h): k for k, h in pool.items() if h["status"] not in ("duplicate", "withdrawn")
    }
    additions = {}
    for item in rows:
        require(isinstance(item, dict), "Invalid hypothesis")
        fields(item, "id", "observation", "mechanism", "prediction")
        name, fact = item["id"], item["observation"]
        require("." not in name and name not in used, "Invalid or duplicate hypothesis ID")
        require(
            "result_" + name not in state["facts"] and fact in view["facts"], "Invalid observation"
        )
        require(
            not {"status", "step", "duplicate_of", "park_reason", "citations", "citation"}
            & item.keys(),
            "Reserved hypothesis field. Attach citations through discovery.",
        )
        used.add(name)
        record = dict(item, step=step, status="available", citations=[])
        match = signatures.setdefault(_signature(item), name)
        if match != name:
            record.update(status="duplicate", duplicate_of=match)
        if "opportunity" in item:
            key = item["opportunity"]
            require(_text(key), "Expected opportunity ID")
            source = state["opportunities"].get(key)
            require(
                source and source["status"] == "open" and source["observation"] == fact,
                "Link an open opportunity with the same observation",
            )
        additions[name] = record
    # A relationship may cite this batch or a visible idea, never a hidden one.
    known = view.get("hypotheses", {}).keys() | additions.keys()
    for name, item in additions.items():
        related = item.get("related", {})
        require(
            isinstance(related, dict)
            and all(k != name and k in known and _text(reason) for k, reason in related.items()),
            "Describe relationships to other known hypotheses",
        )
    pool.update(additions)
    if state["phase"] == "independent":
        state["independent_step"] = step
    # Closing an opportunity between lookups would reveal whether a guided
    # idea duplicated a hidden one. Treat initial discovery as a single batch.
    if state.get("initial_discovery") and "search" in response:
        return
    batch = pool if state.get("initial_discovery") else additions
    links = {}
    for name, item in batch.items():
        if "opportunity" in item and item["status"] == "available":
            links.setdefault(item["opportunity"], []).append(name)
    for key, names in links.items():
        state["opportunities"][key].update(status="promoted", hypotheses=names)


def same_claim(item, original):
    """Only exact matches can share evidence. Case can change a mathematical claim."""
    return all(item.get(k) == original[k] for k in ("observation", "mechanism", "prediction"))


def search_target(state, name, *, attach=False):
    """Resolve guided searches and citations through the same visibility boundary."""
    pool = state["hypotheses"]
    item = pool.get(name)
    blind_step = state.get("independent_step")
    if item and state.get("initial_discovery") and blind_step is not None:
        if item["step"] <= blind_step:
            return None
        if item["status"] == "duplicate":
            original = pool[item["duplicate_of"]]
            # Search the researcher's own wording before deciding whether to transfer.
            if original["step"] == blind_step:
                if attach and not same_claim(item, original):
                    return None
                item = original
    if item and item["status"] in ("available", "parked"):
        return item


def citations(state, proposal):
    """Only direct citations and citations attached to a pool entry were validated."""
    if "citation" in proposal:
        return [proposal["citation"]]
    return state["hypotheses"].get(proposal["id"], {}).get("citations", [])


def withdraw(state, fact):
    for item in state["hypotheses"].values():
        if item["observation"] == fact:
            item.update(status="withdrawn", citations=[])
    state["shortlist"] = [
        k for k in state["shortlist"] if state["hypotheses"][k]["status"] == "available"
    ]


def changes(state, entries):
    """Point to evidence since the most recent ranking, without copying trial payloads."""
    changes = []
    for entry in entries[state["ranked_at"] + 1 : state["callbacks"] + 1]:
        kind, data = entry["kind"], entry["data"]
        result = data.get("result") or {}
        if kind in ("screen", "audit") and not (
            data.get("override")
            or result.get("level")
            or result.get("concern")
            or result.get("opportunities")
        ):
            continue
        if kind == "discover" and not any(
            result.get(key) for key in ("hypotheses", "citations", "leads", "opportunities")
        ):
            continue
        if kind not in (
            "discover",
            "independent",
            "clarify",
            "screen",
            "audit",
            "measure",
            "diagnostic",
            "verification",
            "argue",
            "pilot",
            "search",
        ) and not data.get("error"):
            continue
        changes.append(
            dict(step=data["step"], kind=kind, proposal=data["proposal"], stage=data["stage"])
        )
    for key, outcome in state.get("explored", {}).items():
        if outcome["step"] > state["ranked_at"] and outcome.get("verification") in (
            "refuted",
            "infeasible",
            "inconsistent",
        ):
            changes.append(dict(kind="exploration", step=outcome["step"], proposal=key, stage=None))
    fresh = [k for k, after in state.get("branch_facts", {}).items() if after >= state["ranked_at"]]
    if fresh:
        changes.append(dict(kind="branch_evidence", facts=fresh))
    return changes


def choice_pool(state):
    """Keep untested options intact. Promoted ideas already have a dossier by ID."""
    return {
        key: {"status": "promoted"} if row["status"] == "promoted" else row
        for key, row in state["hypotheses"].items()
    }


def promote(state, view, response, step):
    """The agent judges materiality in its reason. Omission reuses the remaining order."""
    name = response["next"]
    pool = state["hypotheses"]
    require(name in pool, "Choose a known hypothesis")
    fields(response, "falsifier")
    require(
        response["falsifier"].strip() != pool[name]["prediction"].strip(),
        "Prediction repeats falsifier",
    )
    shortlist = response.get("shortlist", state["shortlist"])
    require(
        isinstance(shortlist, list)
        and shortlist
        and all(map(_text, shortlist))
        and len(set(shortlist)) == len(shortlist)
        and shortlist[0] == name,
        "Select the head of a distinct, ordered shortlist",
    )
    park = response.get("park", {})
    require(
        isinstance(park, dict) and all(_text(v) for v in park.values()),
        "Explain each parked hypothesis",
    )
    require(not set(shortlist).intersection(park), "Cannot park a shortlisted hypothesis")
    require(
        all(
            k in pool and pool[k]["status"] in ("available", "parked") for k in [*shortlist, *park]
        ),
        "Only untested hypotheses can be ranked",
    )
    if "shortlist" in response:
        require(
            not state["shortlist"] or view["changes"],
            "Reconsider priorities only after new evidence",
        )
        state["ranked_at"] = step
    else:
        require(not park, "Park alternatives when refreshing the shortlist")
    for key, reason in park.items():
        pool[key].update(status="parked", park_reason=reason)
    for key in shortlist:
        pool[key]["status"] = "available"
        pool[key].pop("park_reason", None)
    state["shortlist"] = shortlist[1:]
    selected = pool[name]
    selected["status"] = "promoted"
    # Reviewers can cite the original mechanism through another dossier.
    proposal = {k: v for k, v in selected.items() if k not in ("status", "step")}
    proposal.update(idea=selected["mechanism"], falsifier=response["falsifier"])
    state["dossiers"][name] = new_dossier(proposal, selected["step"])

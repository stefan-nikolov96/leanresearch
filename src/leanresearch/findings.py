"""Exploratory observations from completed branches, separate from parent trials."""

from .criteria import finite_number
from .dossier import _text, require, unresolved


def _observation(parent, child, dossier):
    """Trace a proposal through child-only results to its shared observation."""
    key = dossier["proposal"]["observation"]
    seen = set()
    # Siblings may independently assign the same local key to different facts.
    while key not in parent["facts"] or parent["facts"][key] != child["facts"].get(key):
        require(key not in seen and key in child["facts"], "Invalid branch observation")
        seen.add(key)
        if key in child.get("branch_facts", {}):
            key = child["facts"][key]["observation"]
        else:
            original = child["dossiers"].get(key.removeprefix("result_"))
            require(key.startswith("result_") and original, "Unknown branch observation")
            key = original["proposal"]["observation"]
    return key


def _scalar_score(score):
    return all(finite_number(score[k]) or _text(score[k]) for k in ("value", "reference"))


def outcome(child, key, run_id):
    """Account for every assignment, even when it yielded no usable observation."""
    result = dict(run_id=run_id, step=child["spec"]["origin"]["callbacks"])
    if child["status"] == "failed":
        return dict(result, status="failed")
    dossier = child["dossiers"][key]
    if unresolved(dossier):
        result["needs_follow_up"] = True
    if "verification" in dossier:
        result["verification"] = dossier["verification"]["status"]
    if dossier["status"] == "completed" and not _scalar_score(dossier["measurement"]):
        return dict(result, status="unsupported")
    return dict(result, status=dossier["status"])


def collect(parent, name, child, rows):
    """Keep the final reviewed score of each new experiment, including losses."""
    origin = child["spec"]["origin"]
    observations = []
    for proposal, dossier in child["dossiers"].items():
        if dossier["status"] != "completed" or not dossier["assessment"]["valid"]:
            continue
        trial = dossier["experiment_step"]
        if trial <= origin["callbacks"]:
            continue
        step = next((i for i in reversed(dossier["steps"]) if rows[i]["kind"] == "measure"), None)
        test = rows[trial]["data"]
        measured = rows[step]["data"].get("result") if step else None
        score = dossier["measurement"]
        require(
            step
            and step > trial
            and rows[trial]["kind"] == "experiment"
            and test.get("inputs") == dossier["design"]["inputs"]
            and isinstance(test.get("result"), dict)
            and test["result"]
            and all(
                rows[i]["data"].get("proposal") == proposal and not rows[i]["data"].get("error")
                for i in (trial, step)
            )
            and isinstance(measured, dict)
            and score == {k: v for k, v in measured.items() if k != "opportunities"},
            "Missing or incompatible branch measurement",
        )
        require(_scalar_score(score), "Branch measurements need scalar values")
        observations.append(
            dict(
                exploratory=True,
                observation=_observation(parent, child, dossier),
                idea=dossier["proposal"]["idea"],
                protocol=dossier["design"]["protocol"],
                source=dict(
                    run_id=name,
                    fork_id=origin["checkpoint_id"],
                    proposal=proposal,
                    experiment_step=trial,
                    measure_step=step,
                ),
                **{k: score[k] for k in ("metric", "baseline", "value", "reference", "meets_rule")},
            )
        )
        if checks := dossier["assessment"]["criteria"]:
            observations[-1]["criteria"] = checks
    require(observations, "Branch has no new reviewed experiments")
    return observations


def attach(state, observations):
    index = state.setdefault("branch_facts", {})
    number = 0
    for item in observations:
        number += 1
        while (key := f"branch_{state['callbacks']}_{number}") in state["facts"]:
            number += 1
        state["facts"][key] = item
        index[key] = state["callbacks"]


def pending(state):
    """New evidence travels with the next response at the existing callback step."""
    return {
        key: state["facts"][key]
        for key, after in state.get("branch_facts", {}).items()
        if after == state["callbacks"]
    }

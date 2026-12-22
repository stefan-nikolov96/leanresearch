"""Exploratory observations from completed branches, separate from parent trials."""

from .criteria import finite_number
from .requirements import matches_claim, direct_measurement, objective_for
from .dossier import _text, measurement_step, require, unresolved, verification_step
from .solution import check_decisions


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
    if "verification" in dossier and matches_claim(
        dossier["formalization"], dossier["verification"]
    ):
        result["verification"] = dossier["verification"]["status"]
        result["checked"] = dossier["verification"]["checked"]
    if (
        dossier["status"] == "completed"
        and "experiment_step" in dossier
        and not _scalar_score(dossier["measurement"])
    ):
        return dict(result, status="unsupported")
    return dict(result, status=dossier["status"])


def collect(parent, name, child, rows):
    """Keep the reviewed evidence of each new result, including losses."""
    origin = child["spec"]["origin"]
    kind = objective_for(child).get("evidence", "empirical")
    observations = []
    for proposal, dossier in child["dossiers"].items():
        if dossier["status"] != "completed" or not dossier["assessment"]["valid"]:
            continue
        source = dict(run_id=name, fork_id=origin["checkpoint_id"], proposal=proposal)
        if kind == "empirical":
            trial = dossier["experiment_step"]
            if trial <= origin["callbacks"]:
                continue
            if "verification" in dossier:
                require(
                    verification_step(dossier, rows) < trial, "Expected verification before trial"
                )
            source.update(experiment_step=trial, measure_step=measurement_step(dossier, rows))
            score = dossier["measurement"]
            require(_scalar_score(score), "Branch measurements need scalar values")
            evidence = {
                k: score[k] for k in ("metric", "baseline", "value", "reference", "meets_rule")
            }
            evidence["protocol"] = dossier["design"]["protocol"]
        else:
            step = verification_step(dossier, rows)
            if step <= origin["callbacks"]:
                continue
            source["verification_step"] = step
            evidence = direct_measurement(dossier["verification"])
        check_decisions(child, dossier, rows)
        observations.append(
            dict(
                exploratory=True,
                observation=_observation(parent, child, dossier),
                idea=dossier["proposal"]["idea"],
                source=source,
                **evidence,
            )
        )
        if checks := dossier["assessment"]["criteria"]:
            observations[-1]["criteria"] = checks
    require(observations, "Branch has no new reviewed evidence")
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

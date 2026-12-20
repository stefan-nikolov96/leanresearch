"""Compare two choices after one discovery, offline with no holdout.

    python -m examples.branch_study
"""

from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.pending_review import OBJECTIVE, READINGS, experiment, measure, screen
from leanresearch.reviewed import Study


DRIFT = {"full": 1, "damped": 0.5}


def policy(phase, view, *, model):
    if phase == "reconnaissance":
        return dict(facts={"trace": READINGS}, interpretations=[])
    if phase == "discover":
        proposal = dict(observation="trace", prediction="Lower error", falsifier="No improvement")
        proposals = [
            dict(proposal, id=k, idea=f"Add {v} to the last reading") for k, v in DRIFT.items()
        ]
        return dict(proposals=proposals)
    if view["completed"]:
        eligible = view["dossiers"][model]["assessment"]["eligible"]
        return dict(
            next="finish", nomination=model if eligible else None, reason="One test per path"
        )
    claim = dict(domain="This trace", claim=f"{model} beats repeat", empirical="Compare errors")
    design = dict(control="repeat", protocol="All four transitions", inputs={"add": DRIFT[model]})
    reason = "Most readings rose" if model == "full" else "Limit overshoot on reversals"
    return dict(next=model, reason=reason, formalization=claim, design=design)


def audit(stage, view):
    value = sum(view["result"]["errors"])
    reference = sum(view["result"]["control"])
    return dict(
        level=0,
        refs=["objective.success", "measurement.value", "measurement.reference"],
        check=f"Summing absolute errors gives {value} against {reference}.",
        counterevidence="Positive drift overshoots the falling transition.",
        scope="These four transitions only.",
    )


def compare(db):
    root = Study(
        db,
        "root",
        objective=OBJECTIVE,
        tools=dict(experiment=experiment, measure=measure),
        policy=partial(policy, model="full"),
        screen=screen,
        audit=audit,
        audit_rate=0,
        search_online=False,
    )
    original = root.start()
    point = next(p for p in root.history() if p["next"] == "prioritize")
    child = root.fork(point["id"], "alternative", policy=partial(policy, model="damped"))
    alternative = child.resume()

    print("Shared readings", original["facts"]["trace"])
    print("Discovered models", ", ".join(original["dossiers"]))
    for label, result in [("root", original), ("alternative", alternative)]:
        ((model, score),) = result["completed"].items()
        metric = f"{score['metric']} {score['value']} vs repeat {score['reference']}"
        print(f"{label} chose {model} | {metric}")


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        compare(Path(folder) / "study.db")

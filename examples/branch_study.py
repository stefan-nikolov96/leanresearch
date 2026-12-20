"""Compare two choices after one discovery, offline with no holdout.

    python -m examples.branch_study
"""

from functools import partial
from pathlib import Path
from tempfile import TemporaryDirectory

from examples.pending_review import OBJECTIVE, READINGS, experiment, measure, screen
from leanresearch.reviewed import Study, run_branches


DRIFT = {"full": 1, "damped": 0.5}


def policy(phase, view, *, model=None):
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
        screen=screen,
        audit=audit,
        audit_rate=0,
        search_online=False,
    )
    packet = root.start()["pending"]
    for phase in ("reconnaissance", "discover"):
        packet = root.submit(packet["id"], policy(phase, packet["view"]))["pending"]
    point = root.history()[-1]
    branches = [
        root.fork(point["id"], f"try-{model}", policy=partial(policy, model=model))
        for model in DRIFT
    ]

    print("Shared readings", packet["view"]["facts"]["trace"])
    print("Discovered models", ", ".join(p["id"] for p in packet["view"]["queue"]))
    preferred = "damped"
    print("Initial preference", preferred, "to limit overshoot")
    results = run_branches(branches)
    for label, result in results.items():
        ((model, score),) = result["completed"].items()
        metric = f"{score['metric']} {score['value']} vs repeat {score['reference']}"
        print(f"{label} chose {model} | {metric}")

    packet = root.aggregate(results.keys())["pending"]
    view = packet["view"]
    change = next(c for c in view["changes"] if c["kind"] == "branch_evidence")

    # Both forecasts were scored on the same transitions. Here lower is better.
    def rank(key):
        fact = view["facts"][key]
        return fact["value"], fact["source"]["proposal"] != preferred

    best = min(change["facts"], key=rank)
    model = view["facts"][best]["source"]["proposal"]
    choice = policy("prioritize", view, model=model)
    choice["reason"] = f"Retest {model} after {best} showed the lowest total error."
    packet = root.submit(packet["id"], choice)["pending"]
    finish = policy("prioritize", packet["view"], model=model)
    result = root.submit(packet["id"], finish)
    print("Parent retested", model, "| nomination", result["status"])


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        compare(Path(folder) / "study.db")

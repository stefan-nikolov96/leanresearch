"""Compare two choices after one discovery, offline with no holdout.

    python -m examples.branch_study
"""

from pathlib import Path
from tempfile import TemporaryDirectory

from examples.pending_review import OBJECTIVE, READINGS, experiment, measure, screen
from leanresearch.requirements import requirements
from leanresearch.reviewed import Study


DRIFT = {"full": 1, "damped": 0.5}
SUPPORTED = requirements(OBJECTIVE)


def policy(phase, view, *, model=None):
    if phase == "reconnaissance":
        return dict(facts={"trace": READINGS}, interpretations=[])
    if phase == "discover":
        proposal = dict(observation="trace", prediction="Lower error", falsifier="No improvement")
        proposals = [
            dict(proposal, id=k, idea=f"Add {v} to the last reading") for k, v in DRIFT.items()
        ]
        return dict(proposals=proposals)
    if phase == "argue":
        return dict(route="reject", impact=view["concern"], test="Repeat the one-lag comparison.")
    if view.get("rejected"):
        return dict(next="finish", reason="The one-lag comparison failed review.")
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
    reply = dict(
        level=0,
        refs=["objective.success", "measurement.value", "measurement.reference"],
        check=f"Summing absolute errors gives {value} against {reference}.",
        counterevidence="Positive drift overshoots the falling transition.",
        scope="These four transitions only.",
    )
    if stage != "selection":
        return reply
    add = DRIFT.get(view["proposal"]["id"])
    expected = dict(control="repeat", protocol="All four transitions", inputs={"add": add})
    score = view["measurement"]
    if (
        view.get("requirements") != SUPPORTED
        or add is None
        or view["design"] != expected
        or view["result"] != experiment(add)
        or (value, reference) != (score["value"], score["reference"])
        or value >= reference
    ):
        return dict(
            level=5,
            refs=[
                "objective.question",
                "objective.constraints",
                "design.protocol",
                "measurement.value",
            ],
            concern="This trace can only test whether one-lag drift lowers error against repeat.",
        )

    def finding(key, text, *refs):
        return dict(statement=SUPPORTED[key], passed=True, check=text, refs=list(refs))

    reply["checks"] = dict(
        objective=finding(
            "objective",
            "Comparing drift with repeat on identical transitions isolates the effect of adding drift.",
            "result.errors",
            "result.control",
        ),
        acceptance=finding(
            "acceptance", reply["check"], "measurement.value", "measurement.reference"
        ),
        constraints=finding(
            "constraints",
            "Each forecast adds a constant to the preceding reading only.",
            "design.inputs",
            "design.protocol",
        ),
        implementation=finding(
            "implementation",
            f"Adding {add} to each preceding reading reproduces all four errors.",
            "design.protocol",
            "design.inputs",
            "result.errors",
        ),
    )
    return reply


def adaptive_policy(phase, view):
    if phase != "prioritize" or view.get("rejected"):
        return policy(phase, view)
    if view["completed"]:
        return policy(phase, view, model=next(iter(view["completed"])))

    trace = view["facts"]["trace"]
    changes = [y - x for x, y in zip(trace, trace[1:])]
    reversal = min(changes) < 0 < max(changes)
    preferred = "damped" if reversal else "full"
    queued = [p["id"] for p in view["queue"]]
    if not view["exploration"]["outcomes"]:
        if reversal and len(queued) > 1:
            return dict(
                reason="Test whether less overshoot on reversals offsets slower tracking on rises.",
                explore=[policy(phase, view, model=k) for k in queued],
            )
        return policy(phase, view, model=preferred)

    # These branches use the same transitions. Prefer less damping only if it wins.
    scores = {
        key: fact
        for key, fact in view["facts"].items()
        if isinstance(fact, dict) and fact.get("exploratory") and fact["meets_rule"]
    }
    if not scores:
        return dict(next="finish", reason="No branch beat repeat.")
    best = min(
        scores, key=lambda k: (scores[k]["value"], scores[k]["source"]["proposal"] != preferred)
    )
    model = scores[best]["source"]["proposal"]
    choice = policy(phase, view, model=model)
    choice["reason"] = f"Retest {model} after {best} showed the lowest total error."
    return choice


def compare(db):
    result = Study(
        db,
        "root",
        objective=OBJECTIVE,
        tools=dict(experiment=experiment, measure=measure),
        policy=adaptive_policy,
        screen=screen,
        audit=audit,
        audit_rate=0,
        search_online=False,
        exploration_concurrency=2,
    ).start()
    print("Shared readings", result["facts"]["trace"])
    for key in result.get("branch_facts", {}):
        score = result["facts"][key]
        metric = f"{score['metric']} {score['value']} vs repeat {score['reference']}"
        print(f"{score['source']['proposal']} | {metric}")
    print("Parent nomination", result["nomination"], "|", result["status"])


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        compare(Path(folder) / "study.db")

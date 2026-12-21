"""Trusted submission fixture exercising the workflow on the persistence control."""
import json
from pathlib import Path
from leanresearch.experiments import backtest
from leanresearch.reviewed import run_reviewed

objective = dict(
    question="Compare",
    baseline="repeat",
    metric="MAE",
    success="Match or improve",
    constraints="History only",
    criteria=[dict(field="p", op="==", threshold=0), dict(field="q", op="==", threshold=0)],
)


def policy(phase, view):
    if phase == "reconnaissance":
        return dict(facts={"history": "Three readings"}, interpretations=[])
    if phase == "discover":
        return dict(
            proposals=[
                dict(
                    id="flat",
                    observation="history",
                    idea="Persist",
                    prediction="Match reference",
                    falsifier="Different error",
                )
            ]
        )
    if phase == "prioritize":
        if view["queue"]:
            return dict(next="flat", reason="Run the control")
        return dict(next="finish", nomination="flat", reason="Same error")
    if phase == "formalize":
        return dict(domain="Gauge", claim="Equal losses", empirical="Check on data")
    if phase == "argue":
        return dict(
            objection=view["concern"],
            impact="Access to future readings would invalidate the comparison.",
            test="Verify that repetition uses a single historical reading.",
            route="proceed",
            reason="The last of the three allowed readings is in the history.",
            refs=["facts.history", "formalization.claim"],
        )
    if phase == "design":
        return dict(control="repeat", protocol="Matched", inputs={"p": 0, "q": 0})


def screen(stage, view):
    if stage == "hypothesis":
        return dict(
            level=4,
            refs=["facts.history", "formalization.claim"],
            concern="Is each repeated value available before its target?",
        )
    if stage == "experiment":
        return dict(
            level=0,
            refs=["formalization.claim", "design.inputs"],
            check="Both coefficients are zero, so forecasts equal the control.",
        )
    assert stage == "evidence"
    score = view["measurement"]
    return dict(
        level=0,
        refs=["objective.metric", "measurement.value"],
        check=f"Candidate MAE {score['value']} versus repeat MAE {score['reference']}.",
        prediction="supported" if score["value"] == score["reference"] else "refuted",
    )


def audit(stage, view):
    if stage == "hypothesis":
        return dict(
            level=0,
            refs=["facts.history", "formalization.claim"],
            check="Persistence uses only the last of the three allowed readings.",
        )
    assert stage == "selection"
    score = view["measurement"]
    assert score["p"] == score["q"] == 0 and score["value"] == score["reference"]

    def finding(key, text, *refs):
        return dict(statement=view["requirements"][key], passed=True, check=text, refs=list(refs))

    return dict(
        checks=dict(
            objective=finding(
                "objective",
                "MAE compares the two controls on paired readings.",
                "measurement.value",
            ),
            acceptance=finding(
                "acceptance",
                "The MAEs are identical.",
                "measurement.value",
                "measurement.reference",
            ),
            constraints=finding(
                "constraints", "Only earlier readings enter the control.", "facts.history"
            ),
            implementation=finding(
                "implementation",
                "Repeat the last value on each matched window.",
                "design.inputs",
                "design.protocol",
            ),
        ),
        level=0,
        refs=["objective.success", "measurement.value"],
        check="The zero-weight pair ties persistence, which the objective permits.",
        rival=None,
        counterevidence="Other pairs might improve on this tie.",
        scope="Control parity on development only.",
    )


def experiment(p, q):
    data = json.loads(Path("development.json").read_text())
    scores = backtest(data, {"repeat": lambda w: w[-1]}, history=3, baseline="repeat")
    return dict(p=p, q=q, loss=scores.scores["repeat"].mae)


def measure(view):
    result = view["result"]
    return dict(
        metric="MAE",
        baseline="repeat",
        value=result["loss"],
        reference=result["loss"],
        p=result["p"],
        q=result["q"],
        meets_rule=True,
    )


state = run_reviewed(
    Path(__file__).with_suffix(".db"),
    "trial",
    objective=objective,
    policy=policy,
    screen=screen,
    audit=audit,
    audit_rate=0,
    tools={"experiment": experiment, "measure": measure},
)
winner = state["completed"][state["nomination"]]
print(
    json.dumps(
        dict(p=winner["p"], q=winner["q"], mae=winner["value"], baseline_mae=winner["reference"])
    )
)

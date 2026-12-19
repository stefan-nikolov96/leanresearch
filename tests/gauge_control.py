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
    if phase == "design":
        return dict(control="repeat", protocol="Matched", inputs={"p": 0, "q": 0})


def screen(stage, view):
    refs = {
        "hypothesis": ["facts.history", "formalization.claim"],
        "experiment": ["formalization.claim", "design.inputs"],
        "evidence": ["objective.metric", "measurement.value"],
    }
    return dict(level=0, refs=refs[stage])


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
    budget=16,
    tools={"experiment": experiment, "measure": measure},
)
winner = state["completed"][state["nomination"]]
print(
    json.dumps(
        dict(p=winner["p"], q=winner["q"], mae=winner["value"], baseline_mae=winner["reference"])
    )
)

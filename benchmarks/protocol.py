"""Small offline decision traces. Run with python -m benchmarks.protocol."""
import argparse
from collections import Counter
from dataclasses import asdict
import json
from pathlib import Path
from tempfile import TemporaryDirectory

import z3

from leanresearch.requirements import requirements
from leanresearch.reviewed import run_reviewed
from leanresearch.verification import check


METRIC = "absolute error sum"
OBJECTIVE = dict(
    question="Which correction predicts the observed response?",
    baseline="zero",
    metric=METRIC,
    success="Beat zero and minimize total error on the same inputs.",
    constraints="Certify any claimed bound before execution.",
)
SUPPORTED = requirements(OBJECTIVE)
BOUND = dict(domain="Real x with |x| <= 1", claim="|2x| <= 1")
SAMPLE = [(-2, -1), (-1, -1), (0, 0), (1, 1), (2, 1)]
RULES = {
    "double": lambda x: 2 * x,
    "direct": lambda x: x,
    "quarter": lambda x: x / 4,
    "half": lambda x: x / 2,
    "clip": lambda x: max(-1, min(1, x)),
}
CASES = {"reject": ["double"], "choose": ["direct", "quarter"], "happy": ["clip"]}


def verify():
    x = z3.Real("x", ctx=z3.Context())
    result = check([z3.Abs(x) <= 1], z3.Abs(2 * x) <= 1)
    return dict(asdict(result), checked=BOUND)


def experiment(rule):
    return {"forecasts": [RULES[rule](x) for x, _ in SAMPLE]}


def measure(view):
    pairs = zip(view["result"]["forecasts"], SAMPLE, strict=True)
    error = sum(abs(y - forecast) for forecast, (_, y) in pairs)
    return dict(metric=METRIC, baseline="zero", value=error, reference=4, meets_rule=error < 4)


def discover(case, view):
    # A fresh discovery context only knows which rival was accepted via the handoff.
    if view.get("opportunities"):
        target = view.get("feedback")
        if not target:
            # With only the contrast available, try intermediate shrinkage.
            target = dict(
                opportunity=next(iter(view["opportunities"])),
                alternative="half",
                prediction="A smaller slope should reduce extreme errors.",
            )
        key = target["opportunity"]
        return {
            "hypotheses": [
                dict(
                    id=target["alternative"],
                    observation=view["opportunities"][key]["observation"],
                    opportunity=key,
                    mechanism=target["alternative"],
                    prediction=target["prediction"],
                )
            ]
        }
    return {
        "hypotheses": [
            dict(
                id=k,
                observation="sample",
                mechanism=k,
                prediction="Reduce absolute error below four",
            )
            for k in CASES[case]
        ]
    }


def choose(view):
    if view.get("rejected"):
        return dict(next="finish", reason="The proposed comparison failed a required check.")
    pool = view["hypotheses"]
    scores = view["completed"]
    options = [k for k in pool if pool[k]["status"] == "available"]
    if view["opportunities"]:
        key = next(iter(view["opportunities"]))
        comparison = dict(opportunity=key, reason="Investigate the unexplained extreme errors.")
        return dict(next="discover", comparison=comparison, reason="Compare the proposed rival.")
    if options and (not scores or any(pool[k].get("opportunity") for k in options)):
        order = sorted(options, key=lambda k: (not pool[k].get("opportunity"), k))
        return dict(
            next=order[0],
            shortlist=order,
            reason="Test the accepted contrast or simplest rule.",
            falsifier="Total error at least four on matched inputs.",
        )
    winner = min(scores, key=lambda k: scores[k]["value"], default=None)
    return dict(next="finish", nomination=winner, reason="Best measured improvement or abstain.")


def formalize(rule):
    if rule == "double":
        return dict(BOUND, verification={})
    return dict(
        domain="Matched development points",
        claim=f"{rule} beats zero",
        empirical="Compare observed errors.",
    )


def design(rule):
    return dict(protocol="Same five inputs", control="zero", inputs={"rule": rule})


def policy(case, phase, view, split):
    if phase == "reconnaissance":
        return dict(facts={"sample": SAMPLE}, interpretations=["The response may saturate."])
    if phase == "discover":
        return discover(case, view)
    if phase == "prioritize":
        reply = choose(view)
        name = reply["next"]
        if not split and name in view["hypotheses"]:
            reply["formalization"] = formalize(name)
            if "empirical" in reply["formalization"]:
                reply["design"] = design(name)
        return reply
    if phase == "formalize":
        return formalize(view["proposal"]["id"])
    if phase == "design":
        return design(view["proposal"]["id"])
    if phase == "argue":
        if view["comments"][-1]["level"] == 5:
            return dict(route="reject", impact=view["concern"])
        if view["stage"] == "selection":
            return dict(
                impact="A better forecast could win.",
                route="reconsider",
                reason="Errors concentrate at both extremes.",
                refs=["measurement.value", "objective.success"],
            )
        return dict(impact="The guarantee fails.", route="reject")
    raise AssertionError(phase)


def screen(stage, view):
    if stage == "hypothesis":
        if "verification" in view:
            return dict(
                level=5, concern="The endpoint is a counterexample.", refs=["verification.status"]
            )
        return dict(
            level=0,
            refs=["facts." + view["proposal"]["observation"], "formalization.claim"],
            check="The proposed rule can be tested on these matched observations.",
        )
    if stage in ("experiment", "plan"):
        assert view["design"]["inputs"]["rule"] == view["proposal"]["id"]
        refs = ["formalization.claim", "design.inputs"]
        if stage == "plan":
            refs.append("facts." + view["proposal"]["observation"])
        return dict(
            level=0,
            refs=refs,
            check="These observations test the claimed gain. The rule and control use matched inputs.",
        )
    assert stage == "evidence"
    value = view["measurement"]["value"]
    return dict(
        level=0,
        refs=["objective.metric", "measurement.value"],
        check=f"Total error {value} against four on the same inputs.",
        prediction="supported" if value < 4 else "refuted",
    )


def audit(stage, view):
    assert stage == "selection" and "selection_reason" not in view
    rule = view["proposal"]["id"]
    baseline = sum(abs(y) for _, y in SAMPLE)
    if (
        view.get("requirements") != SUPPORTED
        or rule not in RULES
        or "empirical" not in view["formalization"]
        or view["formalization"] != formalize(rule)
        or view["design"] != design(rule)
        or view["result"] != experiment(rule)
        or baseline != view["measurement"]["reference"]
        or view["measurement"]["value"] >= baseline
    ):
        return dict(
            level=5,
            refs=[
                "objective.question",
                "objective.success",
                "design.protocol",
                "measurement.value",
            ],
            concern="This test can only compare total error against a zero forecast on five fixed inputs.",
        )
    errors = [
        abs(pred - y) for pred, (_, y) in zip(view["result"]["forecasts"], SAMPLE, strict=True)
    ]
    assert sum(errors) == view["measurement"]["value"]
    if errors == [1, 0, 0, 0, 1] and not view["comments"]:
        return dict(
            level=4,
            refs=["result.forecasts", "facts.sample"],
            concern="All errors are at the two extremes.",
            challenge=dict(
                kind="direction",
                alternative="clip",
                prediction="Both extreme residuals vanish.",
                test="Cap predictions at unit magnitude on the same inputs.",
                why_now="A global rescaling would also alter correct interior values.",
            ),
        )
    scores = {k: a["measurement"]["value"] for k, a in view["alternatives"].items()}
    rival = min(scores, key=scores.get, default=None)
    refs = ["objective.success", "measurement.value"]
    if rival:
        assert sum(errors) < scores[rival]
        refs.append(f"alternatives.{rival}.measurement.value")

    def finding(key, text, *refs):
        return dict(statement=SUPPORTED[key], passed=True, check=text, refs=list(refs))

    return dict(
        level=0,
        refs=refs,
        rival=rival,
        check=f"Recomputed {sum(errors)} against {scores} and zero.",
        counterevidence="Only five points were observed.",
        scope="Development grid only.",
        checks=dict(
            objective=finding(
                "objective",
                f"Comparing {rule} with each observed response gives absolute errors {errors}.",
                "facts.sample",
                "result.forecasts",
            ),
            acceptance=finding(
                "acceptance",
                f"Total error {sum(errors)} beats the zero baseline's {baseline} on the five inputs.",
                "measurement.value",
                "measurement.reference",
            ),
            constraints=finding(
                "constraints",
                "The comparison claims a measured gain without any bound to certify.",
                "formalization.claim",
                "design.protocol",
            ),
            implementation=finding(
                "implementation",
                f"Applying {rule} on the five inputs reproduces the forecasts.",
                "design.protocol",
                "design.inputs",
                "result.forecasts",
            ),
        ),
    )


def run(case, *, split=False):
    counts = Counter()
    executed, confirmed = [], []

    def respond(function, stage, view):
        reply = function(stage, view)
        counts["decisions"] += 1
        for direction, data in [("in", view), ("out", reply)]:
            counts[direction] += len(
                json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
            )
        return reply

    def execute(rule):
        executed.append(rule)
        return experiment(rule)

    def confirm(step):
        rule = step["inputs"]["rule"]
        confirmed.append(rule)
        holdout = [(-3, -1), (0, 0), (3, 1)]
        return dict(accept=sum(abs(RULES[rule](x) - y) for x, y in holdout) < 2)

    with TemporaryDirectory() as tmp:
        result = run_reviewed(
            Path(tmp) / "study.db",
            case,
            objective=OBJECTIVE,
            policy=lambda p, v: respond(lambda k, w: policy(case, k, w, split), p, v),
            screen=lambda s, v: respond(screen, s, v),
            audit=lambda s, v: respond(audit, s, v),
            tools=dict(verification=verify, experiment=execute, measure=measure),
            audit_rate=0,
            confirm=confirm,
            search_online=False,
        )
    if result["status"] == "failed":
        raise RuntimeError(result["reason"])
    return dict(
        case=case,
        status=result["status"],
        winner=result["nomination"],
        experiments=executed,
        confirmed=confirmed,
        rejected=list(result["rejected"]),
        scores={k: v["value"] for k, v in result["completed"].items()},
        audits=result["audit_summary"]["calls"],
        callbacks=result["callbacks"],
        **counts,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--split", action="store_true", help="Request each plan field separately")
    args = parser.parse_args()
    if args.repeat < 1:
        parser.error("--repeat must be positive")
    for case in CASES:
        results = [run(case, split=args.split) for _ in range(args.repeat)]
        if any(r != results[0] for r in results):
            raise RuntimeError(f"Inconsistent repeats for {case}")
        print(json.dumps(results[0]), flush=True)

"""Screen a fitted gauge forecast and two alternatives on the public practice data."""

import argparse
from dataclasses import asdict
from decimal import Decimal
from fractions import Fraction
import json
from pathlib import Path

from leanresearch.discovery import match
from leanresearch.reviewed import run_reviewed

if __package__:
    from .gauge_graph import DATA, compare, confirm, verify
else:
    from gauge_graph import DATA, compare, confirm, verify


def reconnaissance():
    rows = json.loads((DATA / "development.json").read_bytes(), parse_float=Decimal)
    changes = [
        (current - previous, target - current)
        for row in rows.values()
        for previous, current, target in zip(row[1:], row[2:], row[3:])
    ]
    # Fit the next change against the last one through the origin, in tenths.
    scale = sum(x * x for x, _ in changes)
    p = round(10 * sum(x * y for x, y in changes) / scale) if scale else 0
    return {
        "facts": {
            "momentum": {
                "origins": len(changes),
                "same_direction": sum(x * y > 0 for x, y in changes),
                "fitted_tenths": p,
            }
        },
        "interpretations": ["The latest change may be sufficient for predicting the next one."],
    }


def discover(facts):
    query = "absolute value sum"
    hits = match(query, cache=DATA / "library")
    lead = next(m for m in hits if m.hit.formal_name == "Finset.abs_sum_le_sum_abs")
    fitted = max(-6, min(6, facts["momentum"]["fitted_tenths"]))

    def proposal(key, idea, p, q):
        return {
            "id": key,
            "observation": "momentum",
            "idea": idea,
            "inputs": {"p": p, "q": q},
            "prediction": f"({p}, {q}) beats persistence on pooled MAE within the 1.4 bound.",
            "falsifier": "Any admissible perturbation exceeding 1.4 or no strict MAE gain.",
        }

    return {
        "leads": [
            {
                "query": query,
                **asdict(lead),
                "use": "Equal weights cancel the middle error before bounding the absolute sum.",
            }
        ],
        "proposals": [
            proposal("fit", "Apply the rounded least-squares slope to the latest move.", fitted, 0),
            proposal("one", "Damp the latest move to one fifth.", 2, 0),
            proposal("two", "Use one fifth of the two-step change to cancel middle noise.", 2, 2),
        ],
    }


def policy(phase, view):
    if phase == "reconnaissance":
        return reconnaissance()
    if phase == "discover":
        return discover(view["facts"])
    if phase == "prioritize":
        scores = view["completed"]
        pending = {item["id"] for item in view["queue"]}
        if "fit" in pending:
            return {"next": "fit", "reason": "Can the fitted slope meet the sensitivity limit?"}
        if "one" in pending and "fit" in view["rejected"]:
            return {
                "next": "one",
                "reason": "The fit violated the limit. Test damping alone first.",
            }
        if "two" in pending:
            return {
                "next": "two",
                "reason": "Check whether cancellation leaves room for a second change.",
            }
        if "one" in pending:
            return {"next": "one", "reason": "Compare with the simpler damped alternative."}
        eligible = [k for k, s in scores.items() if s["meets_rule"]]
        if not eligible:
            return {"next": "finish", "reason": "No certified rule improved MAE."}
        return {
            "next": "finish",
            "nomination": min(eligible, key=lambda k: Fraction(scores[k]["value"])),
            "reason": "Smallest development MAE among the certified improvements.",
        }
    if phase == "formalize":
        inputs = view["proposal"]["inputs"]
        p, q = inputs["p"], inputs["q"]
        return {
            "claim": f"|10 e0 + {p}(e0 - e1) + {q}(e1 - e2)| ≤ 14",
            "domain": "All independent real reading errors e0, e1, e2 in [-1, 1].",
            "verification": inputs,
        }
    if phase == "argue":
        if view["stage"] != "hypothesis":
            return {
                "objection": view["concern"],
                "impact": "The comparison cannot establish a matched improvement.",
                "test": "Recheck the certified inputs, control and origin count.",
                "route": "design",
            }
        inputs = view["formalization"]["verification"]
        p, q = inputs["p"], inputs["q"]
        coefficients = (10 + p, q - p, -q)
        errors = tuple(1 if c >= 0 else -1 for c in coefficients)
        worst = sum(map(abs, coefficients))
        return {
            "objection": view["concern"],
            "impact": "The rule cannot meet the required worst-case sensitivity.",
            "test": f"Errors {errors} give absolute change {worst}/10, exceeding 14/10.",
            "route": "reject",
        }
    if phase == "design":
        return {
            "inputs": view["formalization"]["verification"],
            "control": "persistence",
            "protocol": "Forecast one step from three past readings at every eligible origin.",
        }
    raise ValueError(phase)


def measure(view):
    run = view["result"]
    scores = run["scores"]
    value = scores["candidate"]["mae"]
    reference = scores[run["baseline"]]["mae"]
    return {
        "metric": "mae",
        "baseline": run["baseline"],
        "value": value,
        "reference": reference,
        "meets_rule": Fraction(value) < Fraction(reference),
    }


def screen(stage, view):
    if stage == "hypothesis":
        check = view["verification"]
        if check["status"] == "refuted":
            return {"verdict": "CHALLENGE", "concern": f"Counterexample {check['witness']}"}
        if check["status"] != "proved":
            return {"verdict": "INCONCLUSIVE", "concern": "The sensitivity bound remains open."}
        refs = ["facts.momentum", "verification.status"]
    elif stage == "experiment":
        design = view["design"]
        if design["inputs"] != view["formalization"]["verification"]:
            return {"verdict": "CHALLENGE", "concern": "Design uses uncertified coefficients."}
        if design["control"] != view["objective"]["baseline"]:
            return {"verdict": "CHALLENGE", "concern": "Comparison changed the baseline."}
        refs = ["formalization.claim", "design.inputs"]
    elif stage == "evidence":
        result = view["result"]
        if sum(result["counts"].values()) != view["facts"]["momentum"]["origins"]:
            return {"verdict": "CHALLENGE", "concern": "Some forecast origins are missing."}
        metric = view["objective"]["metric"]
        control = view["objective"]["baseline"]
        score = view["measurement"]
        value = result["scores"]["candidate"][metric]
        reference = result["scores"][control][metric]
        if (
            score["value"] != value
            or score["reference"] != reference
            or score["meets_rule"] != (Fraction(value) < Fraction(reference))
        ):
            return {"verdict": "CHALLENGE", "concern": "Reported score differs from target MAE."}
        refs = ["objective.metric", "measurement.value"]
    else:
        raise ValueError(stage)
    return {"verdict": "PASS", "refs": refs}


def run(database, run_id, *, resume=False, pause=False):
    return run_reviewed(
        database,
        run_id,
        objective={
            "question": "Can extrapolation beat persistence within the gauge sensitivity limit?",
            "baseline": "persistence",
            "metric": "mae",
            "success": "Strictly reduce pooled one-step MAE on matched origins.",
            "constraints": "Independent real errors in [-1,1] must change forecasts by at most 1.4.",
        },
        budget=32,
        policy=policy,
        screen=screen,
        tools={
            "verification": verify,
            "experiment": lambda p, q: compare((DATA / "development.json").read_bytes(), p, q),
            "measure": measure,
        },
        confirm=confirm,
        pause=pause,
        resume=resume,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, default=Path(".leanresearch/gauge-reviewed.db"))
    parser.add_argument("--run-id", required=True)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--pause", action="store_true")
    mode.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    print(json.dumps(run(args.db, args.run_id, resume=args.resume, pause=args.pause), indent=2))

"""Screen three gauge forecasts and independently challenge the development winner."""

import argparse
from dataclasses import asdict
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
from pathlib import Path

import z3

from leanresearch.discovery import match
from leanresearch.experiments import backtest
from leanresearch.reviewed import run_reviewed
from leanresearch.verification import check

if __package__:
    from .gauge import DATA, change10, forecast
else:
    from gauge import DATA, change10, forecast


def verify(p, q):
    # Isolate generated SMT identifiers from earlier checks in the same process.
    errors = z3.Reals("e0 e1 e2", ctx=z3.Context())
    return check([z3.Abs(e) <= 1 for e in errors], z3.Abs(change10(p, q, *errors)) <= 14)


def compare(raw, p, q):
    traces = json.loads(raw, parse_float=Decimal)
    rules = {"persistence": lambda w: w[-1], "candidate": forecast(p, q)}
    return backtest(traces, rules, history=3, exact=True)


def confirm(step):
    raw = (DATA / "holdout.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != (DATA / "holdout.sha256").read_text().strip():
        raise ValueError("Unexpected holdout data")
    result = compare(raw, **step["inputs"])
    improved = result.scores["candidate"].mae < result.scores["persistence"].mae
    return {"accept": improved, "evidence": result}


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
        "metric_case": {
            "why": "Pooled MAE weights every eligible forecast origin equally.",
            "blind_spot": "A few gauges can get worse even when pooled MAE falls.",
            "alternative": "Check per-gauge gains on the same origins.",
        },
    }


def discover(facts):
    query = "absolute value sum"
    hits = match(query, cache=DATA / "library")
    lead = next(m for m in hits if m.hit.formal_name == "Finset.abs_sum_le_sum_abs")
    fitted = max(-6, min(6, facts["momentum"]["fitted_tenths"]))

    def hypothesis(key, idea, p, q):
        return {
            "id": key,
            "observation": "momentum",
            "mechanism": idea,
            "inputs": {"p": p, "q": q},
            "prediction": f"({p}, {q}) beats persistence on pooled MAE within the 1.4 bound.",
        }

    return {
        "leads": [
            {
                "query": query,
                **asdict(lead),
                "use": "Equal weights cancel the middle error before bounding the absolute sum.",
            }
        ],
        "hypotheses": [
            hypothesis(
                "fit", "Apply the rounded least-squares slope to the latest move.", fitted, 0
            ),
            hypothesis("one", "Damp the latest move to one fifth.", 2, 0),
            hypothesis("two", "Use one fifth of the two-step change to cancel middle noise.", 2, 2),
        ],
    }


def choose_next(view):
    scores = view["completed"]
    if not view["dossiers"]:
        return dict(
            next="fit",
            shortlist=["fit", "two", "one"],
            reason="Check the empirical fit, then the two-step cancellation mechanism.",
        )
    if view["shortlist"]:
        if view["shortlist"] == ["two", "one"] and "fit" in view["rejected"]:
            return dict(
                next="one",
                shortlist=["one", "two"],
                reason="The sensitivity violation makes damping alone the next useful control.",
            )
        return dict(
            next=view["shortlist"][0],
            reason="The remaining comparison still isolates the effect of using a second change.",
        )
    eligible = [k for k in scores if view["dossiers"][k]["assessment"]["eligible"]]
    if not eligible:
        return {"next": "finish", "reason": "No certified rule improved MAE."}
    return {
        "next": "finish",
        "nomination": min(eligible, key=lambda k: Fraction(scores[k]["value"])),
        "reason": "Smallest development MAE among the certified improvements.",
    }


def policy(phase, view):
    if phase == "reconnaissance":
        return reconnaissance()
    if phase == "discover":
        return discover(view["facts"])
    if phase == "prioritize":
        decision = choose_next(view)
        if decision["next"] != "finish":
            decision[
                "falsifier"
            ] = "An admissible perturbation exceeding 1.4 or no strict MAE gain."
        if view.get("pending_diagnostics"):
            decision["diagnostic_impacts"] = {
                key: gauge_impact(check["result"]["gain_by_gauge"])
                for key, check in view["pending_diagnostics"].items()
            }
        if view["opportunities"]:
            decision["comparison"] = {
                "opportunity": next(iter(view["opportunities"])),
                "reason": (
                    "Test the shorter trend as a direct control before seeking new data."
                    if decision["next"] == "one"
                    else "Choose on pooled MAE. Testing the observed split needs fresh traces."
                ),
            }
        return decision
    if phase == "formalize":
        inputs = view["proposal"]["inputs"]
        p, q = inputs["p"], inputs["q"]
        return {
            "family": "two-step trend" if q else "latest change",
            "claim": f"|10 e0 + {p}(e0 - e1) + {q}(e1 - e2)| ≤ 14",
            "domain": "All independent real reading errors e0, e1, e2 in [-1, 1].",
            "verification": inputs,
        }
    if phase == "argue":
        if view["stage"] == "selection":
            return {
                "objection": view["concern"],
                "impact": "The pooled comparison does not justify this winner.",
                "test": "Recompute pooled MAE and compare the remaining eligible rules.",
                "route": "defer",
            }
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
            "protocol": (
                "On each three-reading window add (p * latest change + q * previous change) "
                "/ 10 to the latest reading to predict the next value."
            ),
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
        "coverage": sum(run["counts"].values()) / view["facts"]["momentum"]["origins"],
        "meets_rule": Fraction(value) < Fraction(reference),
    }


def diagnostic(view):
    """Reuse the matched development errors. Positive gains favor the candidate."""
    scores = view["result"]["scores"]
    baseline = scores[view["objective"]["baseline"]]["per_series"]
    candidate = scores["candidate"]["per_series"]
    gains = {key: Fraction(value) - Fraction(candidate[key]) for key, value in baseline.items()}
    result = {"gain_by_gauge": gains}
    losses = [key for key, gain in gains.items() if gain < 0]
    wins = [key for key, gain in gains.items() if gain > 0]
    if losses and wins:
        result["opportunities"] = [
            {
                "id": f"mixed_gains_{view['step']}",
                "observation": "result_two",
                "contrast": f"MAE rose on {', '.join(losses)} and fell on {', '.join(wins)}.",
                "test": "On fresh traces, compare how often changes reverse in the two groups.",
            }
        ]
    return result


def gauge_impact(gains):
    exceptions = [name for name, gain in gains.items() if Fraction(gain) <= 0]
    if exceptions:
        return f"Judge on pooled MAE only. No improvement on {', '.join(exceptions)}."
    return "MAE fell on every development gauge. Report that consistency with the pooled score."


def answer_concern(comment, diagnostics):
    key = str(comment["id"])
    gains = diagnostics.get(key, {}).get("gain_by_gauge")
    response = {
        "id": comment["id"],
        "resolution": "qualified",
        "reason": "The measured gain supports only the pooled comparison.",
        "refs": ["measurement.value"],
    }
    if gains:
        response["refs"].append(f"diagnostics.{key}.gain_by_gauge")
        response["reason"] = comment["impact"]
        if all(Fraction(gain) > 0 for gain in gains.values()):
            response["resolution"] = "resolved"
    return response


def block(concern, *refs):
    return {"level": 5, "concern": concern, "refs": list(refs)}


def screen(stage, view):
    if stage == "hypothesis":
        check = view["verification"]
        if check["status"] == "refuted":
            return block(f"Counterexample {check['witness']}", "verification.witness")
        if check["status"] != "proved":
            return {"verdict": "INCONCLUSIVE", "concern": "The sensitivity bound remains open."}
        review = {
            "level": 0,
            "refs": ["facts.momentum", "verification.status"],
            "check": "Z3 proved extrapolation stays within 1.4 for all allowed errors.",
        }
        if "metric" in view["focus"]:
            review["refs"].append("focus.metric.case.why")
            review["check"] += " MAE weights origins equally. Check individual gauge losses too."
        return review
    if stage == "experiment":
        design = view["design"]
        if design["inputs"] != view["formalization"]["verification"]:
            return block("Design uses uncertified coefficients.", "design.inputs")
        if design["control"] != view["objective"]["baseline"]:
            return block("Comparison changed the baseline.", "design.control")
        review = {
            "level": 0,
            "refs": ["formalization.claim", "design.inputs"],
            "check": f"Design matches certified inputs {design['inputs']} and persistence control.",
        }
        if view["proposal"]["id"] == "two":
            return {
                **review,
                "level": 3,
                "claim": "The two-step trend reduces MAE on every development gauge.",
                "concern": "Large MAE gains on a few gauges could mask losses on others.",
                "diagnostic": {
                    "measurement": "Subtract two-step MAE from persistence MAE on each gauge.",
                    "if_supported": "Report consistent gains across the development gauges.",
                    "if_refuted": "Limit the conclusion to pooled MAE and name the exceptions.",
                },
            }
        return review
    if stage == "evidence":
        result = view["result"]
        if sum(result["counts"].values()) != view["facts"]["momentum"]["origins"]:
            return block("Forecast origin count changed.", "result.counts")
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
            return block("Reported score differs from target MAE.", "measurement.value")
        return {
            "level": 0,
            "refs": ["objective.metric", "measurement.value", "measurement.reference"],
            "check": f"Matched origins give MAE {value} against persistence MAE {reference}.",
            "prediction": "supported" if Fraction(value) < Fraction(reference) else "refuted",
        }
    raise ValueError(stage)


def audit(stage, view):
    """Derive the bound from coefficients and pool losses from individual gauge scores."""
    inputs = view["proposal"]["inputs"]
    if stage == "hypothesis":
        p, q = inputs["p"], inputs["q"]
        worst = abs(10 + p) + abs(q - p) + abs(q)
        if worst > 14:
            return block(f"Aligned errors attain {worst}/10.", "proposal.inputs")
        return {
            "level": 0,
            "refs": ["facts.momentum", "verification.status", "proposal.inputs"],
            "check": f"Absolute error coefficients sum to {worst}/10, within the 14/10 bound.",
        }
    if stage == "experiment":
        if view["design"]["inputs"] != inputs or view["design"]["control"] != "persistence":
            return block("Design departed from the proposal or persistence.", "design.inputs")
        return {
            "level": 0,
            "refs": ["formalization.claim", "design.inputs", "proposal.inputs"],
            "check": f"The original proposal {inputs} will face persistence unchanged.",
        }
    if stage not in ("evidence", "selection"):
        raise ValueError(stage)

    result = view["result"]
    counts = result["counts"]
    candidate = result["scores"]["candidate"]["per_series"]
    control = result["scores"]["persistence"]["per_series"]

    def pooled(errors):
        return sum(n * Fraction(errors[k]) for k, n in counts.items()) / sum(counts.values())

    value, reference = pooled(candidate), pooled(control)
    score = view["measurement"]
    if (value, reference) != (Fraction(score["value"]), Fraction(score["reference"])):
        return block("Pooled MAEs disagree with per-gauge errors.", "result.scores")
    review = {
        "level": 0,
        "refs": ["objective.success", "measurement.value", "result.scores"],
        "check": f"Weighting by gauge counts gives MAE {value} versus persistence {reference}.",
    }
    if stage == "evidence":
        return {**review, "prediction": "supported" if value < reference else "refuted"}
    if value >= reference or not all(c["passed"] for c in view["criteria"]):
        return block("Nominee lacks a strict gain on matched origins.", "measurement.value")

    alternatives = view["alternatives"]
    scores = {k: Fraction(d["measurement"]["value"]) for k, d in alternatives.items()}
    eligible = [k for k, d in alternatives.items() if d["assessment"]["eligible"]]
    rival = min(eligible or alternatives, key=scores.get, default=None)
    if rival is not None:
        ref = f"alternatives.{rival}.measurement.value"
        if rival in eligible and scores[rival] < value:
            return block(
                f"{rival} has lower eligible MAE {scores[rival]} than {value}.",
                "objective.success",
                "measurement.value",
                ref,
            )
        review["refs"].append(ref)
        review["check"] += f" Strongest rival {rival} scored {scores[rival]}."
    losses = [k for k in counts if Fraction(candidate[k]) > Fraction(control[k])]
    return {
        **review,
        "rival": rival,
        "counterevidence": (
            f"Persistence did better on {', '.join(losses)}."
            if losses
            else "No gauge worsened, but the same traces informed the proposals."
        ),
        "scope": "Pooled development MAE only. Performance on fresh traces remains unknown.",
        "responses": [
            answer_concern(comment, view["diagnostics"])
            for comment in view["comments"]
            if comment["status"] == "unresolved"
        ],
    }


PROBLEM = {
    "objective": "Can extrapolation beat persistence within the gauge sensitivity limit?",
    "baseline": "persistence",
    "metric": "mae",
    "acceptance": (
        "Strictly reduce pooled one-step MAE on matched origins. "
        "Among eligible candidates select the minimum pooled development MAE."
    ),
    "constraints": "Independent real errors in [-1,1] must change forecasts by at most 1.4.",
    "criteria": [{"field": "coverage", "op": "==", "threshold": 1}],
}


def run(database, run_id, *, resume=False, pause=False):
    return run_reviewed(
        database,
        run_id,
        problem=PROBLEM,
        policy=policy,
        screen=screen,
        audit=audit,
        audit_rate=0,
        tools={
            "verification": verify,
            "experiment": lambda p, q: compare((DATA / "development.json").read_bytes(), p, q),
            "measure": measure,
            "diagnostic": diagnostic,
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

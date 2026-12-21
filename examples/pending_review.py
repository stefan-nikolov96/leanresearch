"""Offline selection audit in separate processes. No holdout is supplied.

    python -m examples.pending_review start
    python -m examples.pending_review pending
    python -m examples.pending_review submit PACKET_ID < reply.json

Review each statement in view.requirements against the packet's evidence.
Use the packet ID you reviewed. For this four-transition trace a reply could be

{"level":0,"refs":["objective.success","measurement.value","measurement.reference"],
 "check":"Total error fell from 5 to 3.","counterevidence":"The drop from 4 to 3 was worse.",
 "scope":"These four transitions only.",
 "checks":{
   "objective":{"statement":"Does drift help?","passed":true,
     "check":"Testing drift and repeat on the same transitions isolates drift.",
     "refs":["result.errors","result.control"]},
   "acceptance":{"statement":"Lower error","passed":true,
     "check":"Absolute errors sum to 3 for drift and 5 for repeat.",
     "refs":["measurement.value","measurement.reference"]},
   "constraints":{"statement":"One lag","passed":true,
     "check":"The forecast uses only the last reading and a constant.",
     "refs":["design.inputs","design.protocol"]},
   "implementation":{
     "statement":"Can an implementer reconstruct the method and repeat its acceptance test?",
     "passed":true,"check":"Adding one to each prior reading reproduces all four errors.",
     "refs":["design.protocol","design.inputs","result.errors"]}}}
"""

from argparse import ArgumentParser, RawTextHelpFormatter
import json
import sys

from leanresearch.reviewed import Study

READINGS = [3, 4, 3, 5, 6]
SCORE = dict(metric="total absolute error", baseline="repeat")
OBJECTIVE = dict(**SCORE, question="Does drift help?", success="Lower error", constraints="One lag")


def policy(phase, view):
    if phase == "reconnaissance":
        return dict(facts={"trace": READINGS}, interpretations=[])
    if phase == "discover":
        idea = dict(id="drift", observation="trace", idea="Add one", prediction="Lower error")
        return dict(proposals=[dict(idea, falsifier="Equal or higher error")])
    if phase == "argue":
        return dict(route="defer", impact="Keep repeat", test="Collect another trace")
    if not view["queue"]:
        nominee = "drift" if view["dossiers"]["drift"]["assessment"]["eligible"] else None
        return dict(next="finish", nomination=nominee, reason="No more candidates.")
    claim = dict(domain="This trace", claim="Drift beats repeat", empirical="Compare errors")
    design = dict(control="repeat", protocol="All four transitions", inputs={"add": 1})
    return dict(next="drift", reason="Three readings rose.", formalization=claim, design=design)


def experiment(add):
    changes = [y - x for x, y in zip(READINGS, READINGS[1:])]
    return dict(errors=[abs(d - add) for d in changes], control=list(map(abs, changes)))


def measure(view):
    value, reference = sum(view["result"]["errors"]), sum(view["result"]["control"])
    return dict(**SCORE, value=value, reference=reference, meets_rule=value < reference)


def screen(stage, view):
    if stage == "plan":
        refs = ["facts.trace", "formalization.claim", "design.inputs"]
        return dict(level=0, refs=refs, check="Both rules use one lag on all four transitions.")
    score = view["measurement"]
    refs = ["objective.metric", "measurement.value", "measurement.reference"]
    check = f"Total errors are {score['value']} versus {score['reference']}."
    prediction = "supported" if score["meets_rule"] else "refuted"
    return dict(level=0, refs=refs, check=check, prediction=prediction)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__, formatter_class=RawTextHelpFormatter)
    parser.add_argument("action", choices=["start", "pending", "resume", "submit"])
    parser.add_argument("packet_id", nargs="?")
    parser.add_argument("--db", default=".leanresearch/pending-review.db")
    parser.add_argument("--run-id", default="drift")
    args = parser.parse_args()
    if (args.action == "submit") != (args.packet_id is not None):
        parser.error("Supply the reviewed packet ID only for submit")
    tools = dict(experiment=experiment, measure=measure)
    settings = dict(objective=OBJECTIVE, tools=tools, policy=policy, screen=screen)
    study = Study(args.db, args.run_id, **settings, audit_rate=0, search_online=False)
    try:
        if args.action == "pending":
            output = study.pending()
        else:
            if args.action == "submit":
                result = study.submit(args.packet_id, json.load(sys.stdin))
            else:
                result = study.start() if args.action == "start" else study.resume()
            output = result.get("pending") or {key: result[key] for key in ("status", "nomination")}
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(output, indent=2))

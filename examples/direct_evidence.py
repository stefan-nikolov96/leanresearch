"""Prove a bound or compute a maximum offline with python -m examples.direct_evidence."""

from dataclasses import asdict
from pathlib import Path
from tempfile import TemporaryDirectory

import z3

from leanresearch.reviewed import Study
from leanresearch.verification import check


TOTAL, BOUND = 10, 25
QUESTION = "Bound the area of a rectangle with fixed perimeter."
DOMAIN = f"Positive integers x and y with x + y = {TOTAL}."
GOALS = {"proof": f"x * y <= {BOUND}", "computation": "max(x * y) = 25"}
MODEL = "The area of a rectangle with sides x and y is x * y."
REPLAY = "Enumerate x from 1 through 9 with y = 10 - x. Check that the largest area is 25."


def verify(kind):
    if kind == "proof":
        x, y = z3.Ints("x y", ctx=z3.Context())
        proof = check([x > 0, y > 0, x + y == TOTAL], x * y <= BOUND)
        return dict(asdict(proof), checked=dict(domain=DOMAIN, claim=f"x * y <= {BOUND}"))
    # Splitting the sum evenly minimizes the squared difference.
    x = TOTAL // 2
    value = x * (TOTAL - x)
    checked = dict(domain=DOMAIN, claim=f"max(x * y) = {value}")
    return dict(mode="compute", status="checked", value=value, checked=checked)


def policy(phase, view):
    kind = view["objective"]["evidence"]
    if phase == "reconnaissance":
        return dict(facts=dict(sides=DOMAIN), interpretations=[])
    if phase == "discover":
        candidate = dict(
            id="square",
            observation="sides",
            idea="Split the fixed sum evenly.",
            prediction=GOALS[kind],
            falsifier="An admissible rectangle has area above 25.",
        )
        return dict(proposals=[candidate])
    if phase == "prioritize":
        if view["queue"]:
            return dict(next="square", reason="Check the balanced split.")
        eligible = view["dossiers"]["square"]["assessment"]["eligible"]
        winner = "square" if eligible else None
        return dict(next="finish", nomination=winner, reason="One candidate.")
    if phase == "formalize":
        return dict(
            domain=DOMAIN,
            claim=GOALS[kind],
            model=MODEL,
            assumptions="Exact integer arithmetic.",
            replay=REPLAY,
            verification=dict(kind=kind),
        )
    if phase == "argue":
        return dict(route="reject", impact="The result lacks support for this problem.")
    raise ValueError(phase)


def screen(stage, view):
    result = view["verification"]
    refs = ["verification.status", "facts.sides", "objective.success"]
    if view["objective"]["evidence"] == "computation":
        refs.append("verification.value")
    expected = dict(domain=view["facts"]["sides"], claim=view["objective"]["success"])
    if result["checked"] != expected or view["proposal"]["prediction"] != expected["claim"]:
        return dict(level=5, refs=refs, concern="The checker answered a different question.")
    check = f"The checker established {expected['claim']}."
    return dict(level=0, refs=refs, check=check, prediction="supported")


def audit(stage, view):
    # Independently derive the result from the squared difference.
    objective, method = view["objective"], view["formalization"]
    computed = objective["evidence"] == "computation"
    refs = ["verification.status", "objective.success", "facts.sides"]
    if computed:
        refs.append("verification.value")
    expected = "max(x * y) = 25" if computed else "x * y <= 25"
    if (
        objective["question"] != QUESTION
        or not objective["constraints"] == method["domain"] == DOMAIN
        or not objective["success"] == method["claim"] == expected
        or TOTAL != 10
        or method.get("model") != MODEL
        or method.get("assumptions") != "Exact integer arithmetic."
        or method.get("replay") != REPLAY
        or (computed and view["verification"]["value"] != 25)
    ):
        return dict(level=5, refs=refs, concern="The square argument does not apply.")
    argument = "4xy = 100 - (x - y)² gives xy ≤ 25, attained at x = y = 5."
    reply = dict(level=0, refs=refs, check=argument, prediction="supported")
    if stage == "selection":
        reply.update(scope=DOMAIN, counterevidence="Larger sums allow greater area.")
        rules = view.get("requirements", {})
        paths = ["formalization.model", "formalization.assumptions", "formalization.replay"]
        findings = {
            "objective": (
                "The fixed perimeter sets x + y = 10, so bounding xy bounds the area.",
                [
                    "formalization.model",
                    "verification.checked.claim",
                    "verification.checked.domain",
                ],
            ),
            "acceptance": (argument, ["verification.value" if computed else "verification.status"]),
            "constraints": ("Sides 5 and 5 sum to 10.", ["verification.checked.domain"]),
            "implementation": ("Replay checks every width exactly once.", paths),
        }
        if rules.get("objective") != QUESTION or rules.keys() != findings.keys():
            return dict(level=5, refs=refs, concern="The argument misses a requirement.")
        reply["checks"] = {
            key: dict(statement=rules[key], passed=True, check=text, refs=citations)
            for key, (text, citations) in findings.items()
        }
    return reply


def confirm(step):
    # Independently enumerate the frozen problem after nomination.
    maximum = max(x * (10 - x) for x in range(1, 10))
    result = step["result"]
    if step["inputs"]["kind"] == "proof":
        return dict(accept=maximum <= BOUND and result["status"] == "proved")
    return dict(accept=maximum == result["value"])


if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        for kind, goal in GOALS.items():
            problem = dict(
                objective=QUESTION,
                evidence=kind,
                constraints=DOMAIN,
                acceptance=goal,
            )
            result = Study(
                Path(folder) / "study.db",
                kind,
                problem=problem,
                policy=policy,
                screen=screen,
                audit=audit,
                search_online=False,
                tools=dict(verification=verify),
                confirm=confirm,
            ).start()
            solution = result["solution"]
            claim = solution["representation"]["claim"] if solution else result["reason"]
            print(kind, result["status"], claim)

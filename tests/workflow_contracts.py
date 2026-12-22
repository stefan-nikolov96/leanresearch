"""Small offline Study scenarios shared by paired workflow checks."""

from contextlib import closing, contextmanager
from functools import partial
import json
import sqlite3

from examples import branch_study as drift
from leanresearch.reviewed import Study
from tests import diagnostic_cases as diagnostics
from tests.framing_cases import BRIEF, FACTS, IDEA
from tests.reviewed_cases import IDEA as REVERSAL, OBJECTIVE, measure


@contextmanager
def altered(db, row, path, value):
    """Change one journal value for an assertion, then restore the original row."""
    with closing(sqlite3.connect(db)) as conn:
        key = row["id"]
        (original,) = conn.execute("SELECT data FROM evidence WHERE id=?", (key,)).fetchone()
        with conn:
            conn.execute(
                "UPDATE evidence SET data=json_set(data,?,json(?)) WHERE id=?",
                (path, json.dumps(value), key),
            )
        try:
            yield
        finally:
            with conn:
                conn.execute("UPDATE evidence SET data=? WHERE id=?", (original, key))


def discover(db, tools, *, hidden=IDEA, screen=None, audit=None, **intake):
    """Stop when the guided researcher receives the first packet."""
    reopen = partial(
        Study,
        db,
        "trace",
        prompt="Explain the trace.",
        tools=tools,
        screen=screen,
        audit=audit,
        independent=lambda *_: dict(hypotheses=[hidden]),
        search_online=False,
        audit_rate=1,
    )
    study = reopen()
    first = study.start()["pending"]
    brief = study.submit(first["id"], dict(facts=FACTS, brief=BRIEF, **intake))["pending"]
    structure = dict(
        outcome=dict(criterion="Explain the trace", rules_out="Forecast only"),
        skip_search="Inspect sign changes first.",
    )
    return reopen, study.submit(brief["id"], structure)["pending"]


def drift_choice(db, experiment, measure, confirm):
    """Reach the same open choice for a single trial or an ordered comparison."""
    reopen = partial(
        Study,
        db,
        "drift",
        objective=drift.OBJECTIVE,
        tools=dict(experiment=experiment, measure=measure),
        confirm=confirm,
        screen=drift.screen,
        audit=drift.audit,
        audit_rate=0,
        search_online=False,
        exploration_concurrency=1,
    )
    study = reopen()
    packet = study.start()["pending"]
    for phase in ("reconnaissance", "discover"):
        packet = study.submit(packet["id"], drift.policy(phase, packet["view"]))["pending"]
    return reopen, packet


def repair(db, experiment, diagnostic, confirm):
    """Queue two follow-ups before an auditor asks to remeasure their source."""

    def decide(phase, view):
        if phase == "discover" and "result_reverse" in view["facts"]:
            return dict(
                proposals=[
                    dict(REVERSAL, id="child", observation="result_reverse"),
                    dict(REVERSAL, id="rival"),
                ]
            )
        answer = diagnostics.remeasure(phase, view)
        if phase == "prioritize" and "reverse" in view["completed"]:
            if "child" not in view["dossiers"]:
                return dict(
                    next="discover",
                    reason="Check rivals",
                    diagnostic_impacts=answer["diagnostic_impacts"],
                )
            answer.update(next="finish", nomination="reverse", reason="Best measured result")
        return answer

    return Study(
        db,
        "repair",
        objective=OBJECTIVE,
        policy=decide,
        screen=diagnostics.review,
        audit=diagnostics.challenge_score,
        audit_rate=0,
        search_online=False,
        pause=True,
        tools=dict(experiment=experiment, measure=measure, diagnostic=diagnostic),
        confirm=confirm,
    )

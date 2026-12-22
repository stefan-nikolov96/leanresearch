"""Carry a prompt and an independent hypothesis through verification and export."""

from importlib.util import find_spec
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock

from examples import direct_evidence as demo
from leanresearch.checkpoints import solution
from leanresearch.discovery import Hit, Search, VERSION
from leanresearch.journal import Journal
from leanresearch.reviewed import Study, run_reviewed
from tests.search_cases import CITATION, QUESTION
from tests.test_discovery import HIT
from tests.workflow_contracts import altered


def reconnaissance(kind):
    return dict(
        facts=dict(sides=demo.DOMAIN),
        brief=dict(
            objective=demo.QUESTION,
            constraints=demo.DOMAIN,
            sources=dict(objective="prompt", constraints="facts.sides"),
        ),
        evaluation=dict(acceptance=demo.GOALS[kind], evidence=kind),
    )


def decide(phase, view):
    if phase == "reconnaissance":
        return reconnaissance("proof")
    if phase == "structure":
        return dict(
            outcome={"criterion": demo.QUESTION, "rules_out": "Listing rectangles without a bound"},
            skip_search="There are only nine admissible widths to enumerate.",
        )
    if phase == "discover":
        return dict(hypotheses=[])
    if phase == "prioritize" and not view["completed"]:
        return dict(
            next="square",
            shortlist=["square"],
            reason="Check the balanced split.",
            falsifier="An admissible rectangle has area above 25.",
            formalization=demo.policy("formalize", view),
        )
    return demo.policy(phase, view)


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class PromptExecutionTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.verify = Mock(side_effect=demo.verify)

    def settings(self, kind):
        candidate = dict(
            id="square",
            observation="sides",
            mechanism="Split the fixed sum evenly.",
            prediction=demo.GOALS[kind],
        )
        return dict(
            prompt=f"{demo.QUESTION} {demo.DOMAIN}",
            independent=Mock(return_value=dict(hypotheses=[candidate])),
            tools=dict(verification=self.verify),
            search_online=False,
            screen=demo.screen,
            audit=demo.audit,
            audit_rate=0,
            confirm=demo.confirm,
        )

    def test_independent_hypothesis_can_supply_a_confirmed_proof(self):
        result = run_reviewed(self.db, "proof", policy=decide, **self.settings("proof"))
        self.assertEqual(result["status"], "recommended", result["reason"])
        packet = result["solution"]
        self.assertEqual(packet, solution(self.db, "proof"))
        self.assertEqual(packet["candidate"], "square")
        self.assertEqual(packet["verification"]["status"], "proved")
        self.assertEqual(
            packet["verification"]["checked"], dict(domain=demo.DOMAIN, claim=demo.GOALS["proof"])
        )
        self.verify.assert_called_once_with(kind="proof")

    def test_transferred_citation_requires_the_same_prediction_at_export(self):
        settings = self.settings("proof")
        (idea,) = settings["independent"].return_value["hypotheses"]
        hit = Hit(rank=1, **HIT)
        settings["tools"]["search"] = lambda q: Search(
            q, VERSION, 5, "2026-01-01T00:00:00Z", (hit,)
        )

        def guided(phase, view):
            if phase != "discover":
                return decide(phase, view)
            if not view["searches"]:
                return dict(
                    hypotheses=[dict(idea, id="guide")],
                    search=dict(QUESTION, observation="sides", hypothesis="guide"),
                )
            step = view["searches"][0]["step"]
            return dict(hypotheses=[], citations=[dict(CITATION, step=step, hypothesis="guide")])

        result = run_reviewed(self.db, "proof", policy=guided, **settings)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(result["solution"]["candidate"], "square")
        self.assertEqual(len(result["solution"]["representation"]["citations"]), 1)
        source = next(e for e in Journal(self.db).entries("proof") if e["kind"] == "discover")
        with altered(self.db, source, "$.result.hypotheses[0].prediction", "Different bound"):
            with self.assertRaisesRegex(ValueError, "citation"):
                solution(self.db, "proof")
        self.assertEqual(solution(self.db, "proof"), result["solution"])

    def test_imported_branch_evidence_waits_for_blind_discovery_to_finish(self):
        settings = self.settings("computation")
        search = Mock()
        settings["tools"]["search"] = search
        study = Study(self.db, "area", **settings)
        first = study.start()["pending"]
        structure = study.submit(first["id"], reconnaissance("computation"))["pending"]
        before = study.submit(structure["id"], decide("structure", structure["view"]))["pending"]
        self.assertEqual(before["phase"], "discover")
        branch = study.fork(study.history()[-1]["id"], "alternative", policy=decide)
        self.assertEqual(branch.resume()["status"], "unconfirmed")

        imported = study.aggregate(["alternative"])
        (key,) = imported["branch_facts"]
        finding = imported["facts"][key]
        self.assertEqual(finding["source"]["proposal"], "square")
        study = Study(self.db, "area", **settings)
        pending = study.pending()
        self.assertEqual(pending["view"], before["view"])
        for reply in (
            dict(hypotheses=[dict(id="g", observation=key, mechanism="Split", prediction="25")]),
            dict(search=dict(observation=key, decision="Check the bound", query="Product rule")),
            dict(
                hypotheses=[],
                opportunities=[dict(id="gap", observation=key, contrast="Tie", test="Compare")],
            ),
        ):
            pending = study.submit(pending["id"], reply)["pending"]
            self.assertIn("error", pending)
            self.assertEqual(pending["view"], before["view"])
        ranked = study.submit(pending["id"], dict(hypotheses=[]))["pending"]
        self.assertEqual(ranked["phase"], "prioritize")
        self.assertEqual(ranked["view"]["facts"][key], finding)
        self.verify.assert_called_once()
        search.assert_not_called()

    def test_late_assumption_change_preserves_the_checked_computation_and_rule(self):
        settings = self.settings("computation")
        study = Study(self.db, "area", **settings)
        request = study.start()["pending"]

        def submit(reply):
            return study.submit(request["id"], reply)["pending"]

        start = reconnaissance("computation")
        start["brief"]["assumptions"] = ["List rotations separately."]
        start["brief"]["sources"]["assumptions"] = "assumption"
        request = submit(start)
        for phase in ("structure", "discover", "prioritize"):
            self.assertEqual(request["phase"], phase, request.get("error"))
            request = submit(decide(phase, request["view"]))
        before = request["view"]
        self.assertEqual(before["completed"]["square"]["value"], 25)
        clarification = dict(
            subject="assumptions",
            observation="sides",
            question="Do rotated rectangles count as distinct designs?",
            alternatives=[
                dict(interpretation="Yes", consequence="List each ordered pair of sides."),
                dict(interpretation="No", consequence="List each pair once."),
            ],
            impact="high",
            resolution_source="user",
        )
        request = submit(
            dict(next="clarify", reason="Resolve design counts.", clarify=clarification)
        )
        self.assertEqual(request["role"], "user", request.get("error"))
        study = Study(self.db, "area", **settings)
        answer = "Treat rotations as the same design."
        source = f"answer.{request['step']}"
        request = submit(dict(answer=answer))
        self.assertIn("committed", request["view"]["instructions"])
        self.assertNotIn("question must change", request["view"]["instructions"])
        brief = dict(before["brief"], assumptions=[answer])
        brief["sources"] = dict(brief["sources"], assumptions=source)
        rule = start["evaluation"]
        request = submit(dict(brief=brief, evaluation=dict(rule, acceptance="max(x * y) <= 30")))
        self.assertEqual(request["phase"], "reconnaissance")
        self.assertTrue(request["error"])
        request = submit(dict(brief=brief, evaluation=rule))
        self.assertEqual(request["phase"], "prioritize", request.get("error"))
        after = request["view"]
        self.assertEqual(after["brief"]["assumptions"], [answer])
        for key in ("objective", "completed", "dossiers"):
            self.assertEqual(after[key], before[key])
        result = study.submit(request["id"], decide("prioritize", after))
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(solution(self.db, "area")["validation"]["value"], 25)
        settings["independent"].assert_called_once()
        self.verify.assert_called_once_with(kind="computation")

        # A recorded option cannot silently change the meaning of a short answer.
        with sqlite3.connect(self.db) as db:
            changed = db.execute(
                "UPDATE evidence SET data=replace(data,?,?) WHERE run=? AND kind=?",
                ("Do rotated rectangles", "Do reflected rectangles", "area", "prioritize"),
            )
            self.assertGreater(changed.rowcount, 0)
        with self.assertRaisesRegex(ValueError, "incompatible user answer"):
            solution(self.db, "area")

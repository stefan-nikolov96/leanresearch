"""Change one input at a time and check the resulting public requests and evidence."""

from contextlib import closing
from importlib.util import find_spec
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from examples import branch_study as drift
from leanresearch.checkpoints import solution
from leanresearch.discovery import Search, VERSION
from leanresearch.journal import Journal
from tests.exploration_cases import plan
from tests.framing_cases import BRIEF, DECISION, FACTS, IDEA
from tests.search_cases import QUESTION
from tests.workflow_contracts import discover, drift_choice, repair


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class WorkflowContracts(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)

    def test_only_a_changed_evaluation_invalidates_the_metric_case(self):
        rmse = dict(why="Penalize large misses", blind_spot="Outliers", alternative="MAE")
        mae = dict(why="Linear cost", blind_spot="Extreme misses", alternative="RMSE")
        rule = dict(metric="RMSE", baseline="repeat", acceptance="Lower error")
        experiment = Mock()
        tools = dict(experiment=experiment, measure=self.fail)
        for name, metric, replacement, expected in (
            ("presentation", "RMSE", {}, rmse),
            ("changed", "MAE", {}, None),
            ("replaced", "MAE", dict(metric_case=mae), mae),
        ):
            with self.subTest(name=name):
                reopen, packet = discover(
                    self.root / name, tools, evaluation=rule, metric_case=rmse
                )
                study = reopen()

                def send(**response):
                    nonlocal packet
                    packet = study.submit(packet["id"], response)["pending"]
                    self.assertNotIn("error", packet)

                send(hypotheses=[])
                before = packet["view"]
                send(next="clarify", reason="Resolve priorities", clarify=DECISION)
                source = f"answer.{packet['step']}"
                answer = "Show a plot of the comparison."
                send(answer=answer)
                brief = dict(
                    BRIEF, preferences=[answer], sources=dict(BRIEF["sources"], preferences=source)
                )
                send(brief=brief, evaluation=dict(rule, metric=metric), **replacement)
                self.assertEqual(packet["view"]["hypotheses"], before["hypotheses"])
                send(
                    next="blind",
                    shortlist=["blind"],
                    reason="Test reversal",
                    falsifier="Changes usually persist",
                    formalization=dict(domain="Trace", claim="Reversal", empirical="Check signs"),
                )
                for phase in ("screen", "audit"):
                    packet = reopen().pending()
                    self.assertEqual(packet["phase"], phase)
                    view = packet["view"]
                    self.assertEqual(view["facts"], FACTS)
                    self.assertEqual(view["intent"]["preferences"], [answer])
                    self.assertEqual(view["objective"]["metric"], metric)
                    self.assertEqual(view["focus"]["metric"]["case"], expected)
                    if phase == "screen":
                        send(level=0, refs=["facts.trace", "formalization.claim"], check="Signs")
        experiment.assert_not_called()

    def test_hidden_prediction_cannot_change_guided_discovery(self):
        reply = dict(
            opportunities=[
                dict(id=k, observation="trace", contrast=k, test="Compare signs")
                for k in ("alternation", "persistence")
            ],
            hypotheses=[
                dict(IDEA, id="g", opportunity="alternation"),
                dict(IDEA, id="h", mechanism="Inertia", opportunity="persistence"),
            ],
            search=dict(QUESTION, hypothesis="g"),
        )
        views = {}
        for name, hidden in (
            ("different", dict(IDEA, prediction="A change in amplitude")),
            ("match", IDEA),
        ):
            search = Mock(
                return_value=Search(QUESTION["query"], VERSION, 5, "2026-01-01T00:00:00Z", ())
            )
            reopen, first = discover(self.root / name, dict(search=search), hidden=hidden)
            reopen().submit(first["id"], reply)
            draft = reopen().pending()
            self.assertIsNone(draft.get("error"), name)
            search.assert_called_once_with(QUESTION["query"])
            views[name] = (first["view"], draft["view"])
            result = reopen().submit(draft["id"], dict(hypotheses=[], search_impact="No hits"))
            ranked = result["pending"]
            self.assertEqual(ranked["phase"], "prioritize")
            if name == "match":
                self.assertEqual(set(ranked["view"]["opportunities"]), {"alternation"})
                self.assertEqual(ranked["view"]["hypotheses"]["g"]["duplicate_of"], "blind")
            else:
                self.assertFalse(ranked["view"]["opportunities"])
        self.assertEqual(views["match"], views["different"])
        _, guided = views["match"]
        self.assertEqual(set(guided["opportunities"]), {"alternation", "persistence"})

    def test_restart_or_rejected_decision_preserves_the_confirmed_result(self):
        record = Journal.record

        def interrupt(journal, run, kind, label, data):
            key = record(journal, run, kind, label, data)
            if kind == "experiment":
                raise RuntimeError("interrupted after experiment")
            return key

        baseline = None
        for case in ("clean", "invalid", "restart"):
            with self.subTest(case=case):
                db = self.root / case
                trial, measure = Mock(side_effect=drift.experiment), Mock(side_effect=drift.measure)
                confirm = Mock(return_value=dict(accept=True))
                reopen, packet = drift_choice(db, trial, measure, confirm)
                study = reopen()
                choice = drift.policy("prioritize", packet["view"], model="full")
                if case == "invalid":
                    rejected = study.submit(packet["id"], dict(choice, design={}))
                    retry = rejected["pending"]
                    self.assertIn("error", retry)
                    self.assertEqual(retry["step"], packet["step"])
                    self.assertEqual(retry["view"], packet["view"])
                    self.assertFalse(rejected["active"])
                    trial.assert_not_called()
                    packet = retry
                if case == "restart":
                    with patch.object(Journal, "record", interrupt), self.assertRaisesRegex(
                        RuntimeError, "interrupted after experiment"
                    ):
                        study.submit(packet["id"], choice)
                    study = reopen()
                    result = study.resume()
                else:
                    result = study.submit(packet["id"], choice)
                packet = result["pending"]
                finish = drift.policy("prioritize", packet["view"], model="full")
                result = study.submit(packet["id"], finish)
                self.assertEqual(result["status"], "recommended", result["reason"])
                self.assertEqual(result["nomination"], "full")
                self.assertEqual(result["completed"]["full"]["value"], 3)
                trial.assert_called_once_with(add=1)
                measure.assert_called_once()
                confirm.assert_called_once()
                self.assertEqual(result["solution"]["candidate"], "full")
                self.assertEqual(result["solution"], solution(db, "drift"))
                if case == "clean":
                    baseline = result["solution"]
                else:
                    self.assertEqual(result["solution"], baseline)

    def test_sibling_order_preserves_findings_and_parent_eligibility(self):
        for names, increments in (
            (("full", "damped"), (1, 0.5)),
            (("damped", "full"), (0.5, 1)),
        ):
            with self.subTest(order=names):
                trial = Mock(side_effect=drift.experiment)
                confirm = Mock()
                reopen, packet = drift_choice(self.root / names[0], trial, drift.measure, confirm)
                result = reopen().submit(packet["id"], plan(packet["view"], names))
                self.assertEqual(trial.call_args_list, [call(add=x) for x in increments])
                facts = [result["facts"][k] for k in result["branch_facts"]]
                scores = sorted(
                    (f["source"]["proposal"], f["value"], f["reference"], f["meets_rule"])
                    for f in facts
                )
                self.assertEqual(scores, [("damped", 4, 5, True), ("full", 3, 5, True)])
                self.assertFalse(result["completed"])
                self.assertFalse(result["trials"])
                confirm.assert_not_called()

    def test_remeasurement_withdraws_dependents_and_requires_current_evidence(self):
        db = self.root / "study.db"
        trial = Mock(return_value={"error": 2})
        diagnostic = Mock(side_effect=[{"losses": 2}, {"losses": 0, "opportunities": []}])
        confirm = Mock(return_value=dict(accept=True))
        study = repair(db, trial, diagnostic, confirm)
        paused = study.start()
        self.assertEqual(paused["status"], "paused", paused["reason"])
        self.assertIn("result_reverse", paused["facts"])
        self.assertEqual(list(paused["deferred"]), ["child"])
        self.assertEqual([p["id"] for p in paused["queue"]], ["rival"])
        old, current = [e for e in Journal(db).entries("repair") if e["kind"] == "diagnostic"]
        self.assertEqual(old["data"]["comment_id"], current["data"]["comment_id"])

        def replace(**changes):
            data = json.dumps({**current["data"], **changes})
            with closing(sqlite3.connect(db)) as conn, conn:
                conn.execute("UPDATE evidence SET data=? WHERE id=?", (data, current["id"]))

        replace(result=old["data"]["result"])
        with self.assertRaisesRegex(ValueError, "diagnostic"):
            study.resume()
        confirm.assert_not_called()
        replace()
        result = study.resume()
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(result["solution"]["candidate"], "reverse")
        self.assertEqual(solution(db, "repair"), result["solution"])
        for change in (
            dict(result=old["data"]["result"]),
            dict(result={"losses": False}),
            dict(comment_id=999),
            dict(proposal="another"),
            dict(stage="selection"),
            dict(error="failed"),
        ):
            replace(**change)
            with self.subTest(change=change), self.assertRaisesRegex(ValueError, "diagnostic"):
                solution(db, "repair")
        trial.assert_called_once()
        self.assertEqual(diagnostic.call_count, 2)
        confirm.assert_called_once()

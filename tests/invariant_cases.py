"""Change one input at a time and check the resulting public requests and evidence."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, call, patch

from examples import branch_study as drift
from leanresearch.checkpoints import solution
from leanresearch.discovery import Hit, Search, VERSION
from leanresearch.journal import Journal
from tests.diagnostic_cases import challenge_score
from tests.exploration_cases import plan
from tests.framing_cases import BRIEF, DECISION, FACTS, IDEA
from tests.reviewed_cases import approve, measure, policy
from tests.search_cases import CITATION, QUESTION
from tests.test_discovery import HIT
from tests.workflow_contracts import altered, discover, drift_choice, repair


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

    def test_remeasurement_retires_searches_for_the_previous_value(self):
        db = self.root / "remeasure"
        trial = Mock(return_value={"error": 2})
        search = Mock(
            side_effect=lambda q: Search(
                q, VERSION, 5, "2026-01-01T00:00:00Z", (Hit(rank=1, **HIT),)
            )
        )
        tools = dict(
            experiment=trial,
            search=search,
            measure=lambda v: dict(measure(v), value=1 if "feedback" in v else 2),
        )
        rule = dict(metric="MAE", baseline="repeat", acceptance="Lower error")
        reopen, packet = discover(db, tools, screen=approve, audit=challenge_score, evaluation=rule)
        study = reopen()

        def send(**response):
            nonlocal packet
            packet = study.submit(packet["id"], response)["pending"]
            self.assertNotIn("error", packet)

        send(search=QUESTION)
        original = packet["view"]["searches"][0]
        rival = dict(id="rival", observation="trace", mechanism="Trend", prediction="Rises")
        send(
            hypotheses=[rival],
            citations=[dict(CITATION, step=original["step"], hypothesis="rival")],
        )
        first_lead = packet["view"]["leads"][0]
        send(next="blind", shortlist=["blind"], reason="Test reversal", falsifier="No change")
        for phase in ("formalize", "design"):
            send(**policy(phase, packet["view"]))
        self.assertEqual(packet["view"]["completed"]["blind"]["value"], 2)
        send(next="discover", reason="Inspect the measured gain")
        question = dict(QUESTION, observation="result_blind", decision="Could MAE 2 be rescaled?")
        send(search=question)
        old = packet["view"]["searches"][-1]
        child = dict(rival, id="child", observation="result_blind")
        note = {"step": old["step"], "hit": "Independent note"}
        send(
            hypotheses=[child],
            citations=[dict(CITATION, step=old["step"], hypothesis="child")],
            leads=[note],
            search_impact="MAE 2 is below the bound",
        )
        self.assertIn("search_impact", packet["view"])
        send(next="finish", nomination="blind", reason="Lowest error")
        self.assertEqual(packet["phase"], "argue")
        send(route="measure", impact="Wrong error", test="Recount")
        view = reopen().pending()["view"]
        self.assertEqual(view["completed"]["blind"]["value"], 1)
        self.assertEqual(view["leads"], [first_lead, note])
        self.assertEqual(view["hypotheses"]["child"]["status"], "withdrawn")
        self.assertFalse(view["hypotheses"]["child"]["citations"])
        self.assertNotIn("search_impact", view)
        send(next="discover", reason="Inspect the new measurement")
        self.assertEqual(packet["view"]["searches"], [original])
        draft = dict(child, id="new")
        cite = dict(CITATION, step=old["step"], hypothesis="new")
        packet = study.submit(packet["id"], dict(hypotheses=[draft], citations=[cite]))["pending"]
        self.assertIn("error", packet)
        send(search=dict(question, decision="Check the revised MAE"))
        step = packet["view"]["searches"][-1]["step"]
        send(hypotheses=[draft], citations=[dict(cite, step=step)])
        self.assertEqual(packet["view"]["leads"][-1]["step"], step)
        self.assertEqual(Journal(db).entries("trace")[old["step"]]["data"]["inputs"], question)
        trial.assert_called_once()
        self.assertEqual(search.call_count, 3)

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
        rows = Journal(db).entries("repair")
        old, current = [e for e in rows if e["kind"] == "diagnostic"]
        self.assertEqual(old["data"]["comment_id"], current["data"]["comment_id"])
        request = rows[current["data"]["comment_id"]]
        mismatches = (
            (current, "$.result", old["data"]["result"]),
            (request, "$.result.diagnostic.inputs.group", "other"),
        )
        for row, path, value in mismatches:
            with self.subTest(before_confirmation=path), altered(db, row, path, value):
                with self.assertRaisesRegex(ValueError, "diagnostic"):
                    study.resume()
                confirm.assert_not_called()
        result = study.resume()
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(result["solution"]["candidate"], "reverse")
        self.assertEqual(solution(db, "repair"), result["solution"])
        for row, path, value in (
            *mismatches,
            (current, "$.result.losses", False),
            (current, "$.comment_id", 999),
            (current, "$.proposal", "another"),
            (current, "$.stage", "selection"),
            (current, "$.error", "failed"),
        ):
            with self.subTest(export=path), altered(db, row, path, value):
                with self.assertRaisesRegex(ValueError, "diagnostic"):
                    solution(db, "repair")
        trial.assert_called_once()
        self.assertEqual(diagnostic.call_count, 2)
        confirm.assert_called_once()

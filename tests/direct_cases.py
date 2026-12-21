"""Use the checked statement or computation as the evidence for a solution."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from examples import direct_evidence as demo
from leanresearch.checkpoints import solution
from leanresearch.journal import Journal
from leanresearch.reviewed import Study
from leanresearch.solution import proposal
from tests import reviewed_cases as empirical


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class DirectEvidenceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.check = Mock(side_effect=demo.verify)
        self.confirm = Mock(
            side_effect=lambda step: dict(demo.confirm(step), private="sealed-value")
        )

    def screen(self, stage, view):
        self.assertNotIn("metric", view["focus"])
        return demo.screen(stage, view)

    def audit(self, stage, view):
        self.assertNotIn("metric", view["focus"])
        if stage == "selection":
            self.assertEqual(view["requirements"]["objective"], view["objective"]["question"])
        reply = demo.audit(stage, view)
        if view.get("alternatives"):
            reply["rival"] = "second"
            reply["refs"].append("alternatives.second.measurement.status")
        return reply

    def study(self, kind="proof", run_id="run", *, rules=None, **options):
        problem = dict(
            objective=demo.QUESTION,
            evidence=kind,
            constraints=demo.DOMAIN,
            acceptance=demo.GOALS[kind],
        )
        problem.update(rules or {})
        settings = dict(
            policy=demo.policy,
            screen=self.screen,
            audit=self.audit,
            audit_rate=0,
            search_online=False,
            confirm=self.confirm,
            tools=dict(verification=self.check),
        )
        return Study(self.db, run_id, problem=problem, **{**settings, **options})

    def test_confirm_the_frozen_check_without_an_empirical_trial(self):
        for kind in demo.GOALS:
            with self.subTest(kind=kind):
                paused = self.study(kind, kind, pause=True).start()
                self.assertEqual(paused["status"], "paused", paused["reason"])
                self.assertIsNone(paused["solution"])
                self.assertIsNone(solution(self.db, kind))
                saved = self.study(kind, kind)
                result = saved.resume()
                self.assertEqual(result["status"], "recommended", result["reason"])
                self.assertEqual(result["trials"], {})
                packet = result["solution"]
                self.assertEqual(packet, solution(self.db, kind))
                self.assertEqual(packet["problem"]["evidence"], kind)
                checks = result["dossiers"]["square"]["selection_review"]["checks"]
                self.assertEqual(checks["objective"]["statement"], packet["problem"]["objective"])
                self.assertEqual(packet["problem"]["objective"], demo.QUESTION)
                self.assertNotIn("sealed-value", str(packet))
                self.assertNotIn("experiment_step", packet["source"])
                events = Journal(self.db).entries(kind)
                self.assertFalse({"experiment", "measure", "design"} & {r["kind"] for r in events})
                step = packet["source"]["verification_step"]
                self.assertEqual(events[step]["kind"], "verification")
                self.assertEqual(self.confirm.call_args.args[0]["step"], step)
                self.assertEqual(
                    self.confirm.call_args.args[0]["result"], events[step]["data"]["result"]
                )
                self.assertEqual(
                    packet["verification"]["checked"],
                    dict(claim=demo.GOALS[kind], domain=demo.DOMAIN),
                )
                self.assertEqual(packet["implementation"]["inputs"], dict(kind=kind))
                self.assertEqual(result, saved.resume())
                self.assertEqual(events, Journal(self.db).entries(kind))
                if kind == "computation":
                    self.assertEqual(packet["validation"]["value"], 25)
                    events[step]["data"]["result"]["value"] = 25.0
                    with self.assertRaisesRegex(ValueError, "verification"):
                        proposal(kind, result, events)
        self.assertEqual(self.check.call_count, 2)
        self.assertEqual(self.confirm.call_count, 2)

    def test_unchecked_and_contradictory_evidence_cannot_be_confirmed(self):
        pilot = Mock(return_value=dict(works=True))
        screen = Mock(side_effect=self.screen)
        for kind, change in [
            ("proof", dict(status="unknown")),
            ("proof", dict(status="refuted")),
            ("proof", dict(checked={"claim": "Another claim", "domain": demo.DOMAIN})),
            ("proof", dict(mode="exists", status="feasible")),
            ("computation", dict(value=None)),
        ]:
            with self.subTest(change=change):
                self.check.side_effect = lambda kind: dict(demo.verify(kind), **change)
                result = self.study(
                    kind,
                    str(change),
                    tools=dict(verification=self.check, pilot=pilot),
                    screen=screen,
                ).start()
                self.assertEqual(result["status"], "retained", result["reason"])
                self.assertIsNone(result["solution"])
                if change.get("status") == "unknown":
                    self.assertIn("square", result["deferred"])
                else:
                    self.assertIn("square", result["rejected"])
        screen.assert_not_called()
        pilot.assert_not_called()
        self.confirm.assert_not_called()

    def test_only_a_fresh_verification_can_repair_a_direct_result(self):
        def challenge(stage, view):
            if stage == "evidence" and "feedback" not in view:
                return dict(level=5, refs=["verification.status"], concern="Recheck the domain.")
            return self.screen(stage, view)

        study = self.study(policy=None, screen=challenge, confirm=None)
        packet = study.start()["pending"]

        def submit(reply):
            return study.submit(packet["id"], reply)

        for phase in ("reconnaissance", "discover"):
            packet = submit(demo.policy(phase, packet["view"]))["pending"]
        claim = demo.policy("formalize", packet["view"])
        choice = demo.policy("prioritize", packet["view"])
        packet = submit(dict(choice, formalization=claim, design={}))["pending"]
        self.assertIn("Verify", packet["error"])
        packet = submit(choice)["pending"]
        packet = submit(dict(claim=claim["claim"], domain=demo.DOMAIN, empirical="Skip"))["pending"]
        self.assertIn("requires verification", packet["error"])
        for key in ("model", "assumptions", "replay"):
            packet = submit(dict(claim, **{key: " "}))["pending"]
            self.assertIn(key, packet["error"])
        packet = submit(claim)["pending"]
        self.assertEqual(packet["phase"], "argue")
        for route in ("measure", "design", "formalize"):
            attempt = dict(route=route, test="Repeat enumeration", impact="Recheck scope.")
            packet = submit(attempt)["pending"]
            if route != "formalize":
                self.assertIn("formalizing", packet["error"])
        self.assertNotIn("verification", packet["view"])
        packet = submit(claim)["pending"]
        result = submit(demo.policy("prioritize", packet["view"]))
        self.assertEqual(result["status"], "unconfirmed", result["reason"])
        self.assertEqual(self.check.call_count, 2)
        events = Journal(self.db).entries("run")
        steps = [e["data"]["step"] for e in events if e["kind"] == "verification"]
        self.assertEqual(result["dossiers"]["square"]["verification_step"], steps[-1])

    def test_bad_verification_also_stops_an_empirical_experiment(self):
        trial = Mock()
        pilot = Mock(return_value=dict(ok=True))

        def claim(phase, view):
            if phase == "formalize":
                return dict(domain=demo.DOMAIN, claim=demo.GOALS["proof"], verification={})
            return empirical.policy(phase, view)

        def pass_anyway(stage, view):
            refs = ["verification.status", "facts.trace"]
            if "pilot" in view:
                refs.append("pilot.ok")
            return dict(level=0, refs=refs, check="The proposed check covers the stated domain.")

        for status, outcome in [("proved", "rejected"), ("unknown", "deferred")]:
            tools = dict(
                verification=lambda: dict(status=status),
                pilot=pilot,
                experiment=trial,
                measure=empirical.measure,
            )
            result = Study(
                self.db,
                status,
                problem=empirical.PROBLEM,
                policy=claim,
                screen=pass_anyway,
                audit=empirical.audit,
                tools=tools,
                audit_rate=0,
                search_online=False,
            ).start()
            self.assertIn("reverse", result[outcome])
        trial.assert_not_called()
        pilot.assert_called_once()

    def test_checked_but_unsupported_prediction_is_ineligible(self):
        def uncertain(stage, view):
            reply = self.screen(stage, view)
            if stage == "evidence":
                reply["prediction"] = "unresolved"
            return reply

        result = self.study(screen=uncertain).start()
        self.assertEqual(
            result["completed"]["square"],
            dict(status="proved", checked=dict(claim=demo.GOALS["proof"], domain=demo.DOMAIN)),
        )
        self.assertFalse(result["dossiers"]["square"]["assessment"]["eligible"])
        self.confirm.assert_not_called()

    def test_computation_must_meet_its_precommitted_criteria(self):
        result = self.study(
            "computation", rules=dict(criteria=[dict(field="value", op=">=", threshold=26)])
        ).start()
        self.assertEqual(result["status"], "retained")
        self.assertEqual(
            result["completed"]["square"],
            dict(status="checked", value=25, checked=demo.verify("computation")["checked"]),
        )
        self.assertFalse(result["dossiers"]["square"]["assessment"]["eligible"])
        self.confirm.assert_not_called()

    def test_unconfirmed_or_declined_proofs_remain_findings(self):
        self.assertEqual(self.study(confirm=None).start()["status"], "unconfirmed")
        self.confirm.side_effect = None
        self.confirm.return_value = {"accept": False}
        result = self.study(run_id="decline").start()
        self.assertEqual(result["status"], "retained")
        self.assertIsNone(result["solution"])
        self.confirm.assert_called_once()

    def test_selection_rejects_a_different_question_or_an_unmet_rule_without_confirmation(self):
        for rule in [
            dict(objective="Find the minimum perimeter for a fixed area."),
            dict(requirements=dict(strict="Prove that every area is strictly below 25.")),
        ]:
            with self.subTest(rule=rule):
                result = self.study(run_id=next(iter(rule)), rules=rule, confirm=None).start()
                self.assertEqual(result["status"], "retained", result["reason"])
                self.assertIsNone(result["nomination"])
                self.assertIn("square", result["rejected"])

    def test_exploratory_proofs_return_a_fact_and_cannot_supply_parent_confirmation(self):
        def explore(phase, view):
            answer = demo.policy(phase, view)
            if phase == "prioritize" and view["queue"]:
                answer["next"] = view["queue"][0]["id"]
            if phase == "discover":
                answer["proposals"].append(dict(answer["proposals"][0], id="second"))
            if (
                phase == "prioritize"
                and view.get("exploration")
                and not view["exploration"]["outcomes"]
            ):
                return dict(
                    explore=[dict(next=k) for k in ("square", "second")],
                    reason="Check the two candidates independently.",
                )
            return answer

        result = self.study(policy=explore, exploration_concurrency=2).start()
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(self.check.call_count, 4)
        self.confirm.assert_called_once()
        imported = [
            f for f in result["facts"].values() if isinstance(f, dict) and f.get("exploratory")
        ]
        self.assertEqual(len(imported), 2)
        for fact in imported:
            self.assertIn("verification_step", fact["source"])
            self.assertNotIn("experiment_step", fact["source"])

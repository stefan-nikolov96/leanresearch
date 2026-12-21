"""Exercise the actual SQLite runner with isolated, deterministic research callbacks."""

from importlib.util import find_spec
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.journal import Journal
from leanresearch.requirements import requirements
from leanresearch.reviewed import run_reviewed


OBJECTIVE = dict(
    question="Would a reversal help?",
    baseline="repeat",
    metric="MAE",
    success="Strictly lower matched MAE",
    constraints="Lagged inputs only",
)
REVERSAL_RULES = requirements(OBJECTIVE)
PROBLEM = dict(
    objective=OBJECTIVE["question"],
    acceptance=OBJECTIVE["success"],
    constraints=OBJECTIVE["constraints"],
    metric=OBJECTIVE["metric"],
    baseline=OBJECTIVE["baseline"],
)
IDEA = dict(
    id="reverse",
    observation="trace",
    idea="Reverse a stale move",
    prediction="Less error than repeat on delayed readings",
    falsifier="Matched error is no lower",
)
REFS = {
    "hypothesis": ["facts.trace", "formalization.claim"],
    "experiment": ["formalization.claim", "design.inputs"],
    "evidence": ["objective.metric", "measurement.value"],
    "selection": ["objective.success", "measurement.value"],
}


def comparison(stage, view):
    if stage == "hypothesis":
        check = "Paired updates let us test whether reversing the first move beats repeat."
    elif stage == "experiment":
        check = "The lagged inputs allow reverse and repeat to use the same forecast windows."
    else:
        score = view["measurement"]
        check = f"Matched MAE was {score['value']} versus {score['reference']} for repeat."
        if stage == "evidence":
            check += " The pooled score leaves the subgroup prediction open."
            return dict(refs=REFS[stage], check=check, prediction="unresolved")
    return dict(refs=REFS[stage], check=check)


def checked_selection(view, response):
    score = view["measurement"]
    design = view["design"]
    inputs = design.get("inputs", {})
    if score["metric"] == "pipes":
        from tests.metric_cases import FLIGHT_RULES

        rules = FLIGHT_RULES
        passed = (
            score["value"] > score["reference"]
            and design["protocol"] == "Matched layouts"
            and inputs == {"plan": "compact"}
        )
        goal = "Pipes cleared on the same layouts compare survival up to the episode cap."
        gain = f"The compact policy cleared {score['value']} pipes against {score['reference']} for repeat."
        constraint = "The compact and repeat policies used matched layouts."
    else:
        rules = REVERSAL_RULES
        passed = (
            score["metric"] == "MAE"
            and score["value"] < score["reference"]
            and design["protocol"] == "Matched windows"
            and (
                not inputs
                or inputs in ({"average": True}, {"p": 2, "q": 2})
                or inputs.get("lag", 0) > 0
            )
        )
        goal = "Matched error compares the proposed correction with repeating the last reading."
        gain = f"Matched MAE fell from {score['reference']} to {score['value']}."
        constraint = f"{design['protocol']} uses the preceding readings only."
    if view.get("requirements") != rules or not passed:
        return dict(
            level=5,
            refs=[
                "objective.question",
                "objective.success",
                "objective.constraints",
                "measurement.value",
            ],
            concern="This comparison does not establish all the stated requirements.",
        )

    def finding(key, text, *refs):
        return dict(statement=rules[key], passed=True, check=text, refs=list(refs))

    response["checks"] = dict(
        objective=finding("objective", goal, "design.protocol", "measurement.value"),
        acceptance=finding("acceptance", gain, "measurement.value", "measurement.reference"),
        constraints=finding("constraints", constraint, "design.protocol"),
        implementation=finding(
            "implementation",
            f"Replay {design['protocol']} with {inputs or view['proposal']['idea']}.",
            "design.protocol",
            "design.inputs" if inputs else "proposal.idea",
        ),
    )
    return response


def approval(stage, view, **verdict):
    response = dict(comparison(stage, view), **verdict)
    if stage == "selection":
        alternatives = view["alternatives"]
        scores = {k: v["measurement"]["value"] for k, v in alternatives.items()}
        rival = min(scores, key=scores.get, default=None)
        if rival is not None:
            response["check"] += f" Rival {rival} scored {scores[rival]}."
            response["refs"] = [*REFS[stage], f"alternatives.{rival}.measurement.value"]
        response.update(
            rival=rival,
            counterevidence="A pooled improvement may hide losses on delayed readings.",
            scope="Matched development windows only.",
            responses=[],
        )
        return checked_selection(view, response)
    return response


def approve(stage, view):
    return approval(stage, view, verdict="PASS")


def audit(stage, view):
    return approval(stage, view, level=0)


def note(stage, level, concern, view=None):
    return dict(comparison(stage, view), level=level, claim=IDEA["prediction"], concern=concern)


def qualify(comment):
    return dict(
        id=comment["id"],
        resolution="qualified",
        reason="The improvement applies to the pooled sample only.",
        refs=["measurement.value"],
    )


def policy(phase, view):
    if phase == "reconnaissance":
        return {"facts": {"trace": "Updates arrive in pairs"}, "interpretations": ["Use trend"]}
    if phase == "discover":
        return {"proposals": [IDEA]}
    if phase == "prioritize":
        if view["queue"]:
            return {"next": view["queue"][0]["id"], "reason": "Test a different sign"}
        eligible = (k for k in view["completed"] if view["dossiers"][k]["assessment"]["eligible"])
        winner = next(eligible, None)
        return {"next": "finish", "nomination": winner, "reason": "Queue is empty"}
    if phase == "formalize":
        return dict(domain="Lagged pairs", claim="Reverse beats repeat", empirical="Needs data")
    if phase == "design":
        return dict(control="repeat", protocol="Matched windows", inputs={"lag": 2})
    if phase == "argue":
        return dict(
            objection=view["concern"],
            impact="Could reverse the decision",
            test="Compare on a trace with a known answer",
            route="reject",
        )
    raise AssertionError(phase)


def two_proposals(phase, view):
    if phase == "discover":
        return {"proposals": [IDEA, dict(IDEA, id="other")]}
    return policy(phase, view)


def measure(view):
    return dict(
        metric="MAE",
        baseline="repeat",
        value=view["result"]["error"],
        reference=3,
        meets_rule=view["result"]["error"] < 3,
    )


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class ReviewedTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.study = Mock(side_effect=policy)
        self.compare = Mock(return_value={"error": 2})
        self.confirm = Mock(return_value={"accept": True})
        self.tools = {"experiment": self.compare, "measure": measure}

    def run_study(self, run_id="trial", **overrides):
        options = dict(
            objective=OBJECTIVE,
            policy=self.study,
            screen=approve,
            audit=audit,
            audit_rate=0,
            tools=self.tools,
            confirm=self.confirm,
        )
        result = run_reviewed(self.db, run_id, **{**options, **overrides})
        entries = Journal(self.db).entries(run_id)
        self.kinds = [e["kind"] for e in entries]
        calls = sum(k not in ("research", "selection", "confirmation") for k in self.kinds)
        self.assertEqual(calls, result["callbacks"])
        return result

    def test_selection_objects_to_an_unrecognized_acceptance_threshold(self):
        result = self.run_study(objective=dict(OBJECTIVE, success="MAE must be lower than 1."))
        self.assertIn("reverse", result["rejected"])
        self.assertIsNone(result["nomination"])
        self.confirm.assert_not_called()

    def test_protocol_rejects_an_unrelated_question_before_confirmation(self):
        from benchmarks import protocol

        with patch.dict(protocol.OBJECTIVE, question="How long does each forecast take?"):
            result = protocol.run("happy")
        self.assertEqual(result["status"], "retained")
        self.assertEqual(result["rejected"], ["clip"])
        self.assertEqual(result["confirmed"], [])

    def test_unconfirmed_drift_rejects_a_changed_constraint(self):
        from functools import partial
        from examples import branch_study as demo

        with patch.dict(demo.OBJECTIVE, constraints="Do not use the previous reading."):
            result = run_reviewed(
                self.db,
                "drift",
                objective=demo.OBJECTIVE,
                policy=partial(demo.policy, model="full"),
                screen=demo.screen,
                audit=demo.audit,
                audit_rate=0,
                search_online=False,
                tools=dict(experiment=demo.experiment, measure=demo.measure),
            )
        self.assertEqual(result["status"], "retained", result.get("reason"))
        self.assertIn("full", result["rejected"])
        self.assertIsNone(result["nomination"])

    def test_blind_discovery_then_reprioritize_from_reviewed_observations(self):
        def adapt(phase, view):
            if phase == "discover":
                if "result_reverse" in view["facts"]:
                    return {"proposals": []}
                view["objective"]["metric"] = "bias"
            if phase == "prioritize" and view["completed"] and not rediscovered:
                rediscovered.append(True)
                return {"next": "discover", "reason": "Look for a rival"}
            return policy(phase, view)

        rediscovered = []
        self.study.side_effect = adapt
        result = self.run_study()
        self.assertEqual(result["status"], "recommended")
        views = [v for (p, v), _ in self.study.call_args_list if p == "discover"]
        self.assertEqual(len(views), 2)
        for view in views:
            self.assertEqual(
                set(view), {"objective", "callbacks", "facts", "lean_finder", "searches"}
            )
            self.assertEqual(view["searches"], [])
        self.assertEqual(views[1]["facts"]["result_reverse"]["value"], 2)
        self.assertEqual(result["spec"]["objective"]["metric"], "MAE")
        self.assertEqual(result["interpretations"], ["Use trend"])
        self.assertEqual(self.kinds.count("screen"), 3)
        self.assertEqual(self.kinds.count("audit"), 1)
        self.assertNotIn("argue", self.kinds)
        self.assertNotIn("pilot", self.kinds)

    def test_audit_can_reopen_design_and_scoring_without_redoing_the_experiment(self):
        def independent(stage, view):
            if stage in routes and view.get("feedback", {}).get("route") != routes[stage]:
                return dict(verdict="CHALLENGE", refs=REFS[stage], concern="Check the control")
            return approve(stage, view)

        routes = {"experiment": "design", "evidence": "measure"}

        def revise(phase, view):
            out = policy(phase, view)
            if phase == "argue":
                out["route"] = routes[view["stage"]]
            if phase == "design" and "feedback" in view:
                out["inputs"]["lag"] = 3
            return out

        self.study.side_effect = revise
        audit = Mock(side_effect=independent)
        measured = Mock(side_effect=measure)
        self.tools["measure"] = measured
        result = self.run_study(audit=audit, audit_rate=1)
        self.assertEqual(result["status"], "recommended")
        self.assertEqual((audit.call_count, self.kinds.count("argue")), (6, 2))
        self.assertEqual(self.kinds.count("formalize"), 1)
        for args, _ in audit.call_args_list:
            self.assertNotIn("verdict", args[1])
        self.assertEqual(measured.call_count, 2)
        handoff = result["solution"]
        measurements = [i for i, kind in enumerate(self.kinds) if kind == "measure"]
        self.assertEqual(handoff["source"]["measure_step"], measurements[-1])
        self.assertEqual(handoff["implementation"]["inputs"], {"lag": 3})
        self.assertEqual(measured.call_args.args[0]["feedback"]["route"], "measure")
        self.compare.assert_called_once_with(lag=3)

    def test_no_evidence_no_pass(self):
        for i, refs in enumerate([[], ["facts.trace"], ["facts.trace", "formalization.fake"]]):
            r = self.run_study(str(i), screen=lambda s, v: dict(approve(s, v), refs=refs))
            self.assertEqual(r["status"], "failed")
        self.compare.assert_not_called()
        self.confirm.assert_not_called()

    def test_silent_notes_and_advice_stay_local_and_audits_are_blind(self):
        def screen(stage, view):
            if view["proposal"]["id"] == "reverse":
                if stage == "hypothesis":
                    return note(stage, 0, "Delay has several possible causes")
                if stage == "experiment":
                    return note(stage, 1, "Report how many readings were delayed")
            return dict(level=0, **comparison(stage, view))

        reviewer = Mock(side_effect=screen)
        auditor = Mock(side_effect=approve)
        result = self.run_study(policy=two_proposals, screen=reviewer, audit=auditor, audit_rate=1)
        self.assertEqual(result["status"], "recommended")
        self.assertEqual(set(result["dossiers"]), {"reverse", "other"})
        comments = result["dossiers"]["reverse"]["comments"]
        self.assertEqual([c["level"] for c in comments], [0, 1])
        self.assertEqual(result["dossiers"]["other"]["comments"], [])
        self.assertEqual(reviewer.call_count, 6)
        self.assertEqual(auditor.call_count, 7)
        for callback in (reviewer, auditor):
            for (stage, view), _ in callback.call_args_list:
                visible = [c["level"] for c in view["comments"]]
                expected = (
                    stage in ("evidence", "selection") and view["proposal"]["id"] == "reverse"
                )
                self.assertEqual(visible, [1] if expected else [])
        self.assertNotIn("argue", self.kinds)

    def test_only_the_nominee_needs_its_qualification_addressed(self):
        def screen(stage, view):
            if stage == "hypothesis":
                return note(stage, 2, "Delay-specific gains are not measured separately")
            return approve(stage, view)

        def resolve(stage, view):
            if stage == "selection":
                return dict(approve(stage, view), responses=[qualify(c) for c in view["comments"]])
            return approve(stage, view)

        self.compare.side_effect = [{"error": 4}, {"error": 2}]
        auditor = Mock(side_effect=resolve)
        result = self.run_study(policy=two_proposals, screen=screen, audit=auditor)
        self.assertEqual(result["nomination"], "other")
        self.assertEqual(result["status"], "recommended")
        self.assertEqual(self.kinds.count("screen"), 6)
        selection = [v for (s, v), _ in auditor.call_args_list if s == "selection"]
        self.assertEqual([v["proposal"]["id"] for v in selection], ["other"])
        (comment,) = selection[0]["comments"]
        self.assertEqual(comment["status"], "unresolved")
        event = Journal(self.db).entries("trial")[comment["id"]]["data"]
        self.assertEqual((event["stage"], event["proposal"]), ("hypothesis", "other"))
        self.assertEqual(result["dossiers"]["other"]["comments"][0]["status"], "qualified")
        self.confirm.assert_called_once()

    def test_selection_cannot_skip_or_misdirect_a_response(self):
        def screen(stage, view):
            if stage == "evidence":
                return note(stage, 2, "The pooled result may hide delayed readings", view)
            return approve(stage, view)

        def resolve(stage, view):
            if stage == "selection":
                answer = qualify(view["comments"][0])
                return dict(approve(stage, view), responses=answers(answer))
            return approve(stage, view)

        cases = {
            "missing": lambda a: [],
            "wrong_id": lambda a: [dict(a, id=a["id"] + 1)],
            "duplicate": lambda a: [a, a],
            "bad_ref": lambda a: [dict(a, refs=["measurement.missing"])],
        }
        for case, answers in cases.items():
            with self.subTest(case=case):
                result = self.run_study(case, screen=screen, audit=resolve)
                self.assertEqual(self.kinds.count("screen"), 3)
                self.assertEqual(self.kinds.count("audit"), 1)
                self.assertEqual(result["status"], "failed")
                self.assertIsNone(result["nomination"])
                self.confirm.assert_not_called()

    def test_invalid_or_conflicting_levels_cannot_advance(self):
        def screen(stage, view):
            return {**note(stage, 1, "Check the delay count"), **fields}

        invalid = [dict(level=level) for level in (True, 1.0, -1, 6)]
        invalid.append(dict(level=1, verdict="PASS"))
        for i, fields in enumerate(invalid):
            with self.subTest(fields=fields):
                result = self.run_study(str(i), screen=screen)
                self.assertEqual(result["status"], "failed")
        self.compare.assert_not_called()
        self.confirm.assert_not_called()

    def test_baseline_drift_overrides_a_nonblocking_qualification(self):
        def screen(stage, view):
            if stage == "evidence":
                return note(stage, 2, "The pooled result may hide delayed readings", view)
            return approve(stage, view)

        self.tools["measure"] = lambda view: dict(measure(view), baseline="mean")
        result = self.run_study(screen=screen)
        self.assertIn("baseline", result["rejected"]["reverse"]["objection"])
        self.assertEqual(self.kinds.count("argue"), 1)
        self.confirm.assert_not_called()

    def test_challenges_and_violations_require_an_argument(self):
        for level in (4, 5):
            with self.subTest(level=level):
                result = self.run_study(
                    str(level),
                    screen=lambda stage, view: dict(
                        level=level, refs=REFS[stage], concern="The lag uses a future value"
                    ),
                )
                self.assertIn("reverse", result["rejected"])
                self.assertEqual(self.kinds.count("argue"), 1)
        self.compare.assert_not_called()
        self.confirm.assert_not_called()

    def test_novel_idea_gets_one_pilot_or_is_deferred(self):
        def uncertain(stage, view):
            if stage == "hypothesis" and not view.get("pilot", {}).get("resolved"):
                return dict(verdict="INCONCLUSIVE", concern="Is the timing recorded?")
            if "pilot" in view:
                return dict(approve(stage, view), refs=[*REFS[stage], "pilot.resolved"])
            return approve(stage, view)

        for available, resolved in ((True, True), (True, False), (False, False)):
            pilot = Mock(return_value={"resolved": resolved})
            tools = {**self.tools, "pilot": pilot} if available else self.tools
            result = self.run_study(str((available, resolved)), screen=uncertain, tools=tools)
            self.assertEqual(pilot.call_count, int(available))
            self.assertEqual("reverse" in result["deferred"], not resolved)
            self.assertEqual(result["status"], "recommended" if resolved else "retained")
            self.assertNotIn("argue", self.kinds)
        self.compare.assert_called_once()

    def test_pilot_returns_to_the_auditor_and_must_be_cited(self):
        def reviewer(stage, view):
            if stage != "hypothesis":
                return approve(stage, view)
            if "pilot" not in view:
                return dict(verdict="INCONCLUSIVE", concern="Timing uncertain")
            return approve(stage, view)

        self.tools["pilot"] = lambda view: {"time": "before forecast"}
        result = self.run_study(audit=reviewer, audit_rate=1)
        self.assertEqual(self.kinds[-4:], ["audit", "pilot", "audit", "selection"])
        self.assertEqual(result["status"], "failed")
        self.assertIn("pilot", result["reason"])
        self.compare.assert_not_called()

    def test_citing_a_repeated_label_is_not_an_evidence_review(self):
        def labels(stage, view):
            if stage == "evidence":
                return dict(
                    approve(stage, view), refs=["objective.baseline", "measurement.baseline"]
                )
            return approve(stage, view)

        result = self.run_study(screen=labels)
        self.assertEqual(result["status"], "failed")
        self.confirm.assert_not_called()

    def test_bad_confirmation_record_cannot_promote_on_resume(self):
        self.assertEqual(self.run_study(pause=True)["status"], "paused")
        Journal(self.db).record("trial", "confirmation", "Frozen experiment", {"accept": "no"})
        with self.assertRaisesRegex(ValueError, "confirmation"):
            self.run_study(resume=True)
        self.confirm.assert_not_called()

    def test_metric_switch_reopens_measurement_before_review(self):
        def score(view):
            if "feedback" in view:
                return measure(view)
            return dict(measure(view), metric="bias")

        def reroute(phase, view):
            response = policy(phase, view)
            if phase == "argue":
                response["route"] = "measure"
            return response

        self.tools["measure"] = score
        result = self.run_study(policy=reroute)
        self.assertEqual(result["status"], "recommended")
        self.assertEqual(result["completed"]["reverse"]["metric"], "MAE")
        self.assertEqual(self.kinds.count("measure"), 2)
        self.assertEqual(self.kinds[self.kinds.index("measure") + 1], "argue")
        self.compare.assert_called_once()
        overrides = [
            e["data"]["override"]
            for e in Journal(self.db).entries("trial")
            if "override" in e["data"]
        ]
        self.assertEqual(
            overrides, [{"verdict": "CHALLENGE", "concern": "Measurement changed metric"}]
        )

    def test_bad_argument_cannot_bypass_hypothesis_review(self):
        def bypass(phase, view):
            out = policy(phase, view)
            if phase == "argue":
                out["route"] = "design"
            return out

        def challenge(stage, view):
            return dict(verdict="CHALLENGE", refs=REFS[stage], concern="Weak claim")

        result = self.run_study(policy=bypass, screen=challenge)
        self.assertEqual(result["status"], "failed")
        self.assertIn("argue", self.kinds)
        self.assertNotIn("design", self.kinds)
        self.compare.assert_not_called()

    def test_refuted_claim_cannot_be_waved_through(self):
        def formal(phase, view):
            if phase == "formalize":
                return dict(claim="Uniform improvement", domain="All inputs", verification={})
            return policy(phase, view)

        pass_with_solver = Mock(
            return_value=dict(
                approve("hypothesis", {}), refs=["facts.trace", "verification.status"]
            )
        )
        self.tools["verification"] = lambda: dict(
            status="refuted",
            mode="prove",
            checked=dict(claim="Uniform improvement", domain="All inputs"),
        )
        result = self.run_study(policy=formal, screen=pass_with_solver)
        self.assertIn("refuted", result["rejected"]["reverse"]["objection"])
        pass_with_solver.assert_not_called()
        self.assertEqual(self.kinds[self.kinds.index("verification") + 1], "argue")
        self.compare.assert_not_called()

    def test_rediscovery_preserves_queue_and_defers_failed_tool(self):
        def branch(phase, view):
            if phase == "discover":
                if "feedback" in view:
                    return {"proposals": [dict(IDEA, id="new")]}
                return {"proposals": [IDEA, dict(IDEA, id="other")]}
            response = policy(phase, view)
            if phase == "argue":
                response["route"] = "discover"
            return response

        def challenge(stage, view):
            if view["proposal"]["id"] == "reverse":
                return dict(
                    verdict="CHALLENGE", refs=REFS[stage], concern="No distinguishing prediction"
                )
            return approve(stage, view)

        self.compare.side_effect = [OSError("bad trace"), {"error": 2}]
        result = self.run_study(policy=branch, screen=challenge)
        self.assertIn("reverse", result["rejected"])
        self.assertIn("bad trace", result["deferred"]["other"])
        self.assertEqual(result["nomination"], "new")

    def test_ineligible_result_cannot_be_nominated(self):
        def force(phase, view):
            if phase == "prioritize" and view["completed"]:
                return dict(next="finish", nomination="reverse", reason="Prefer new")
            return policy(phase, view)

        self.compare.return_value = {"error": 3}
        result = self.run_study(policy=force)
        self.assertFalse(result["completed"]["reverse"]["meets_rule"])
        self.assertEqual(result["status"], "failed")
        self.confirm.assert_not_called()

    def test_long_study_recovers_committed_experiment_and_preserves_pause(self):
        def explore(phase, view):
            if phase == "discover" and view["callbacks"] < 1000:
                return {"proposals": []}
            if phase == "prioritize" and not view["queue"] and not view["completed"]:
                return {"next": "discover", "reason": "Consider another explanation"}
            return policy(phase, view)

        self.study.side_effect = explore
        record = Journal.record
        connect = sqlite3.connect

        def temporary_connection(*args, **kwargs):
            # Test a callback interruption without forcing a disk flush for every step.
            connection = connect(*args, **kwargs)
            connection.execute("PRAGMA synchronous = OFF")
            return connection

        def crash(journal, run, kind, label, data):
            key = record(journal, run, kind, label, data)
            if kind == "experiment":
                raise RuntimeError("interruption")
            return key

        with (
            patch.object(sqlite3, "connect", temporary_connection),
            patch.object(Journal, "record", crash),
            self.assertRaisesRegex(RuntimeError, "interruption"),
        ):
            self.run_study(pause=True)
        with self.assertRaises(ValueError):
            self.run_study(resume=True, objective=dict(OBJECTIVE, metric="bias"))
        paused = self.run_study(resume=True)
        self.assertEqual(paused["status"], "paused")
        self.assertGreater(paused["callbacks"], 1000)
        self.assertEqual(self.study.call_args.args[1]["callbacks"], paused["callbacks"] - 2)
        self.confirm.assert_not_called()
        self.confirm.return_value = {"accept": False}
        final = self.run_study(resume=True)
        self.assertEqual(final["status"], "retained")
        self.assertEqual(final["callbacks"], paused["callbacks"])
        self.assertEqual(self.run_study(resume=True), final)
        self.compare.assert_called_once()
        self.confirm.assert_called_once()
        self.assertEqual(self.kinds[-3:], ["audit", "selection", "confirmation"])

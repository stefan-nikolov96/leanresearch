from copy import deepcopy
from fractions import Fraction
from importlib.util import find_spec
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from benchmarks.gauge.collect import collect, packets
from benchmarks.gauge.evaluate import evaluate, rerun
from benchmarks.gauge.oracle import bound10, leaderboard, mae, read_traces
from benchmarks.gauge.prepare import stage
from benchmarks.gauge.score import reviewed_choice
from leanresearch.journal import Journal
from leanresearch.solution import proposal
from leanresearch.verification import Check, replay
from tests.test_gauge_staging import invoke


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class ReviewedGaugeTests(unittest.TestCase):
    def test_refute_before_spending_a_run_then_confirm_only_the_best(self):
        from examples import gauge_reviewed as gauge

        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "study.db"
            with (
                patch.object(gauge, "policy", wraps=gauge.policy) as policy,
                patch.object(gauge, "compare", wraps=gauge.compare) as compare,
                patch.object(gauge, "diagnostic", wraps=gauge.diagnostic) as diagnostic,
                patch.object(gauge, "confirm", wraps=gauge.confirm) as confirm,
            ):
                paused = gauge.run(db, "practice", pause=True)
                self.assertEqual(paused["status"], "paused")
                self.assertIsNone(paused["solution"])
                confirm.assert_not_called()
                concerns = [view for (phase, view), _ in policy.call_args_list if phase == "argue"]
                self.assertEqual([v["stage"] for v in concerns], ["hypothesis"])
                rejected = concerns[0]["formalization"]["verification"]
                self.assertGreater(bound10(**rejected), 14)
                self.assertEqual(compare.call_count, 2)
                diagnostic.assert_called_once()
                dossier = paused["dossiers"]["two"]
                (comment,) = (c for c in dossier["comments"] if c["level"] == 3)
                self.assertEqual(comment["stage"], "experiment")
                self.assertEqual(comment["status"], "qualified")
                gains = dossier["diagnostics"][str(comment["id"])]["gain_by_gauge"]
                self.assertEqual({k for k, v in gains.items() if Fraction(v) < 0}, {"g01", "g04"})
                self.assertIn("g01, g04", comment["impact"])
                self.assertEqual(paused["callbacks"], 29)
                log = Journal(db).entries("practice")
                audits = [e["data"] for e in log if e["kind"] == "audit"]
                self.assertEqual(
                    [(a["proposal"], a["triggers"]) for a in audits],
                    [("one", ["new_family"]), ("two", ["new_family"]), ("two", ["nomination"])],
                )
                approval = audits[-1]["result"]
                checks = approval["checks"]
                self.assertEqual(
                    set(checks), {"objective", "acceptance", "constraints", "implementation"}
                )
                self.assertTrue(all(item["passed"] for item in checks.values()))
                for field in ("objective", "acceptance", "constraints"):
                    self.assertEqual(checks[field]["statement"], gauge.PROBLEM[field])
                self.assertIn("measurement.value", checks["objective"]["refs"])
                self.assertIn("verification.status", checks["objective"]["refs"])
                self.assertIn("verification.status", checks["constraints"]["refs"])
                self.assertIn("design.inputs", checks["implementation"]["refs"])
                self.assertIn("design.protocol", checks["implementation"]["refs"])
                self.assertEqual(approval["rival"], "one")
                self.assertIn("alternatives.one.measurement.value", approval["refs"])
                self.assertIn(paused["completed"]["one"]["value"], approval["check"])
                self.assertIn("g01, g04", approval["counterevidence"])
                self.assertEqual(approval, dossier["selection_review"])
                self.assertTrue(dossier["assessment"]["eligible"])
                self.assertEqual(dossier["assessment"]["criteria"][0]["actual"], 1)
                self.assertEqual(paused["queue"], [])
                ((key, opportunity),) = paused["opportunities"].items()
                self.assertEqual(opportunity["observation"], "result_two")
                self.assertIn("g01, g04", opportunity["contrast"])
                choices = [
                    entry["data"]["result"] for entry in log if entry["kind"] == "prioritize"
                ]
                self.assertEqual(choices[-1]["next"], "finish")
                self.assertEqual(choices[-1]["comparison"]["opportunity"], key)
                self.assertEqual(
                    choices[-1]["diagnostic_impacts"], {str(comment["id"]): comment["impact"]}
                )
                final = gauge.run(db, "practice", resume=True)
                solution = final["solution"]
                self.assertEqual(solution["candidate"], "two")
                self.assertEqual(solution["problem"], gauge.PROBLEM)
                self.assertEqual(solution["approach"], dossier["proposal"]["idea"])
                for field in ("claim", "domain", "model", "assumptions"):
                    self.assertEqual(
                        solution["representation"][field], dossier["formalization"][field]
                    )
                self.assertEqual(solution["verification"]["status"], "proved")
                self.assertEqual(
                    solution["verification"]["checked"], dossier["verification"]["checked"]
                )
                self.assertEqual(solution["implementation"]["inputs"], {"p": 2, "q": 2})
                self.assertEqual(solution["implementation"]["replay"], dossier["design"]["replay"])
                self.assertEqual(set(solution["checks"]), set(checks))
                self.assertEqual(solution["validation"]["value"], dossier["measurement"]["value"])
                self.assertTrue(solution["validation"]["criteria"][0]["passed"])
                self.assertIn("g01, g04", solution["limitations"]["counterevidence"])
                self.assertEqual(
                    solution["limitations"]["qualifications"][0]["reason"],
                    comment["answer"]["reason"],
                )
                source = solution["source"]
                self.assertEqual(source["run_id"], "practice")
                for kind in ("experiment", "measure", "verification", "audit"):
                    self.assertEqual(log[source[kind + "_step"]]["kind"], kind)
                    self.assertEqual(log[source[kind + "_step"]]["data"]["proposal"], "two")
                self.assertEqual(final["callbacks"], 29)
                before = Journal(db).entries("practice")
                exported = subprocess.check_output(
                    [sys.executable, "-m", "leanresearch", "solution", str(db), "practice"]
                )
                self.assertEqual(json.loads(exported), solution)
                self.assertEqual(before, Journal(db).entries("practice"))
                for field, value in [("inputs", {"p": 9, "q": 9}), ("error", "failed")]:
                    tampered = deepcopy(before)
                    tampered[source["verification_step"]]["data"][field] = value
                    with self.assertRaisesRegex(ValueError, "verification"):
                        proposal("practice", final, tampered)
                for section, field in (
                    ("formalization", "model"),
                    ("formalization", "assumptions"),
                    ("design", "replay"),
                ):
                    tampered = deepcopy(final)
                    tampered["dossiers"]["two"][section][field] = "Use only the first gauge."
                    with self.subTest(field=field), self.assertRaises(ValueError):
                        proposal("practice", tampered, before)
                confirm.assert_called_once()
                self.assertEqual(compare.call_count, 3)
                self.assertEqual(
                    compare.call_args.args[0], (gauge.DATA / "holdout.json").read_bytes()
                )
                diagnostic.assert_called_once()
                self.assertEqual(final["dossiers"]["two"]["comments"], dossier["comments"])

        dev = read_traces("development")
        _, p, q = leaderboard(dev)[0]
        self.assertEqual(paused["nomination"], "two")
        self.assertEqual(
            sorted(map(Fraction, gains.values())),
            sorted(mae([row], 0, 0)[1] - mae([row], p, q)[1] for row in dev),
        )
        self.assertEqual(confirm.call_args.args[0]["inputs"], {"p": p, "q": q})
        self.assertEqual(set(paused["completed"]), {"one", "two"})
        self.assertIn(
            "Finset.abs_sum_le_sum_abs", {lead["hit"]["formal_name"] for lead in paused["leads"]}
        )
        for key, pair in [("one", (2, 0)), ("two", (p, q))]:
            candidate = paused["dossiers"][key]
            self.assertEqual(
                candidate["formalization"]["verification"], candidate["design"]["inputs"]
            )
            self.assertEqual(candidate["design"]["inputs"], dict(zip(("p", "q"), pair)))
            certificate = dict(candidate["verification"])
            self.assertEqual(
                certificate.pop("checked"),
                {k: candidate["formalization"][k] for k in ("claim", "domain")},
            )
            self.assertEqual(replay(Check(**certificate)), "proved")
            self.assertLessEqual(bound10(*pair), 14)
            score = paused["completed"][key]
            self.assertEqual(Fraction(score["value"]), mae(dev, *pair)[1])
            self.assertEqual(Fraction(score["reference"]), mae(dev, 0, 0)[1])

        self.assertEqual(final["status"], "recommended")
        scores = final["confirmation"]["evidence"]["scores"]
        rows = read_traces("holdout")
        self.assertEqual(Fraction(scores["candidate"]["mae"]), mae(rows, p, q)[1])
        self.assertEqual(Fraction(scores["persistence"]["mae"]), mae(rows, 0, 0)[1])

    def test_changed_statement_cannot_spend_an_experiment_on_a_different_proof(self):
        from examples import gauge_reviewed as gauge

        policy = gauge.policy
        for field, before, after in (("claim", "≤ 14", "≤ 12"), ("domain", "[-1, 1]", "[-2, 2]")):

            def change_statement(phase, view):
                result = policy(phase, view)
                if phase == "formalize" and view["proposal"]["id"] == "two":
                    self.assertEqual(result["verification"], {"p": 2, "q": 2})
                    self.assertIn(before, result[field])
                    result[field] = result[field].replace(before, after)
                return result

            with self.subTest(field=field), tempfile.TemporaryDirectory() as root:
                db = Path(root) / "study.db"
                with patch.object(gauge, "policy", change_statement):
                    result = gauge.run(db, field, pause=True)
                experiments = [
                    e["data"]["proposal"]
                    for e in Journal(db).entries(field)
                    if e["kind"] == "experiment"
                ]
                self.assertEqual(experiments, ["one"])
                self.assertIn("two", result["rejected"])
                self.assertEqual(result["nomination"], "one")

    def test_unchecked_prose_blocks_selection_and_measured_regressions_block_nomination(self):
        from examples import gauge_reviewed as gauge

        extra = " No individual development gauge may regress relative to persistence."
        for field in ("objective", "acceptance", "constraints", "criteria"):
            problem = deepcopy(gauge.PROBLEM)
            if field == "criteria":
                problem["criteria"].append(dict(field="regressions", op="==", threshold=0))
                problem["acceptance"] += extra
            else:
                problem[field] += extra
            with self.subTest(field=field), tempfile.TemporaryDirectory() as root:
                db = Path(root) / "study.db"
                with patch.object(gauge, "PROBLEM", problem), patch.object(
                    gauge, "confirm"
                ) as confirm:
                    result = gauge.run(db, field)
                confirm.assert_not_called()
                self.assertIsNone(result["nomination"])
                self.assertIsNone(result["solution"])
                if field == "criteria":
                    for key, count in (("one", 3), ("two", 2)):
                        dossier = result["dossiers"][key]
                        self.assertEqual(dossier["measurement"]["regressions"], count)
                        self.assertFalse(dossier["assessment"]["eligible"])
                    self.assertFalse(result["deferred"])
                else:
                    self.assertEqual(set(result["deferred"]), {"one", "two"})

    def test_selection_without_confirmation_reports_the_unconfirmed_winner(self):
        from examples import gauge_reviewed as gauge

        with tempfile.TemporaryDirectory() as root, patch.object(gauge, "confirm", None):
            result = gauge.run(Path(root) / "study.db", "development-only")
        self.assertEqual(result["status"], "unconfirmed", result["reason"])
        self.assertEqual(result["nomination"], "two")
        checks = result["dossiers"]["two"]["selection_review"]["checks"]
        self.assertEqual(checks["objective"]["statement"], gauge.PROBLEM["objective"])
        self.assertTrue(checks["objective"]["passed"])
        self.assertIsNone(result["solution"])

    def test_selection_defers_a_handoff_describing_the_wrong_experiment(self):
        from examples import gauge_reviewed as gauge

        policy = gauge.policy

        def incorrect_replay(phase, view):
            decision = policy(phase, view)
            if phase == "design" and view["proposal"]["id"] == "two":
                decision["replay"] = "Report the median absolute error over the first gauge."
            return decision

        with tempfile.TemporaryDirectory() as root, patch.object(gauge, "policy", incorrect_replay):
            result = gauge.run(Path(root) / "study.db", "wrong-replay", pause=True)
        self.assertIn("handoff", result["deferred"]["two"]["objection"])
        self.assertEqual(result["nomination"], "one")

    def test_tied_eligible_rules_use_smaller_coefficients_regardless_of_score_order(self):
        from examples import gauge_reviewed as gauge

        choose = gauge.choose_next

        def reverse_scores(view):
            return choose(dict(view, completed=dict(reversed(view["completed"].items()))))

        with tempfile.TemporaryDirectory() as root:
            data = Path(root)
            (data / "development.json").write_text('{"rising": [0, 0, 1, 1.3]}')
            (data / "library").symlink_to(gauge.DATA / "library", target_is_directory=True)
            with patch.object(gauge, "DATA", data), patch.object(
                gauge, "choose_next", reverse_scores
            ):
                result = gauge.run(data / "study.db", "eligible-tie", pause=True)
        scores = result["completed"]
        self.assertEqual(scores["one"]["value"], scores["two"]["value"])
        self.assertFalse(result["deferred"])
        self.assertEqual(result["nomination"], "one")

    def test_weaker_nomination_is_challenged_before_freezing(self):
        from examples import gauge_reviewed as gauge

        choose = gauge.choose_next

        def prefer_shorter_trend(view):
            decision = choose(view)
            if decision.get("nomination") and "one" in view["completed"]:
                decision.update(nomination="one", reason="Prefer a single change.")
            return decision

        with tempfile.TemporaryDirectory() as root, patch.object(
            gauge, "choose_next", prefer_shorter_trend
        ):
            result = gauge.run(Path(root) / "study.db", "weaker", pause=True)
        self.assertEqual(result["status"], "paused", result["reason"])
        self.assertIn("two", result["deferred"]["one"]["objection"])
        self.assertEqual(result["nomination"], "two")
        self.assertIsNone(result["dossiers"]["two"]["selection_review"]["rival"])

    def test_repeated_diagnostic_after_repair_preserves_new_observation(self):
        from examples import gauge_reviewed as gauge

        screen = gauge.screen

        def revise(stage, view):
            if stage == "evidence" and view["proposal"]["id"] == "two" and "feedback" not in view:
                return dict(level=4, concern="Review the controls", refs=["measurement.value"])
            return screen(stage, view)

        with tempfile.TemporaryDirectory() as root, patch.object(gauge, "screen", revise):
            result = gauge.run(Path(root) / "study.db", "repair", pause=True)
        self.assertEqual(result["status"], "paused", result["reason"])
        self.assertEqual(result["nomination"], "two")
        self.assertCountEqual(
            [o["status"] for o in result["opportunities"].values()], ["withdrawn", "open"]
        )
        dossier = result["dossiers"]["two"]
        self.assertEqual(len(dossier["diagnostics"]), 1)
        self.assertTrue(any("g01" in c.get("impact", "") for c in dossier["comments"]))

    def test_tied_development_scores_retain_persistence_without_confirmation(self):
        from examples import gauge_reviewed as gauge

        with tempfile.TemporaryDirectory() as root:
            data = Path(root)
            (data / "development.json").write_text('{"flat": [1, 1, 1, 1]}')
            (data / "library").symlink_to(gauge.DATA / "library", target_is_directory=True)
            with patch.object(gauge, "DATA", data), patch.object(gauge, "confirm") as confirm:
                result = gauge.run(data / "study.db", "tie")
            confirm.assert_not_called()
        self.assertEqual(result["status"], "retained")
        self.assertEqual(set(result["completed"]), {"fit", "one", "two"})
        for dossier in result["dossiers"].values():
            assessment = dossier["assessment"]
            self.assertTrue(assessment["valid"])
            self.assertEqual(assessment["prediction"], "refuted")
            self.assertFalse(assessment["eligible"])
        self.assertFalse(result["opportunities"])
        (comment,) = result["dossiers"]["two"]["comments"]
        self.assertIn("flat", comment["impact"])
        self.assertIsNone(result["nomination"])
        self.assertIsNone(result["confirmation"])

    def test_compact_plan_binds_both_reviews_to_the_executed_inputs(self):
        from leanresearch.reviewed import run_reviewed
        from tests.reviewed_cases import OBJECTIVE, audit, measure, policy

        def decide(phase, view):
            decision = policy(phase, view)
            if phase == "prioritize" and view["queue"]:
                decision.update(
                    formalization=policy("formalize", view),
                    design=dict(policy("design", view), inputs={"p": 2, "q": 2}),
                )
            return decision

        def review(stage, view):
            if stage == "plan":
                return dict(
                    level=0,
                    refs=["facts.trace", "formalization.claim", "design.inputs"],
                    check="The proposed coefficients use only the two available updates.",
                )
            return audit(stage, view)

        with tempfile.TemporaryDirectory() as root:
            db = Path(root) / "study.db"
            run_reviewed(
                db,
                "trial",
                objective=OBJECTIVE,
                policy=decide,
                screen=review,
                audit=lambda stage, view: review(stage, view),
                audit_rate=1,
                tools=dict(
                    experiment=lambda p, q: dict(p=p, q=q, error=2),
                    measure=lambda v: dict(measure(v), p=2, q=2),
                ),
            )
            log = Journal(db).entries("trial")
        answer = dict(p=2, q=2, mae=2, baseline_mae=3)
        self.assertTrue(reviewed_choice(log, answer))
        for kind in ("screen", "audit", "prioritize"):
            index = next(i for i, e in enumerate(log) if e["kind"] == kind)
            self.assertFalse(reviewed_choice(log[:index] + log[index + 1 :], answer))
        for kind, change in (
            ("prioritize", lambda d: d["result"]["formalization"].update(verification={})),
            ("experiment", lambda d: d["inputs"].update(p=1)),
            ("audit", lambda d: d["result"]["refs"].remove("formalization.claim")),
            ("audit", lambda d: d["result"]["refs"].remove("design.inputs")),
            ("audit", lambda d: d["result"]["refs"].remove("facts.trace")),
        ):
            with self.subTest(kind=kind, change=change):
                altered = deepcopy(log)
                change(next(e["data"] for e in altered if e["kind"] == kind))
                self.assertFalse(reviewed_choice(altered, answer))

    def test_submission_must_match_the_reviewed_choice_on_every_replay(self):
        # Exercise the staged participant API without handing it the worked example.
        script = Path(__file__).with_name("gauge_control.py").read_text()
        with tempfile.TemporaryDirectory() as root:
            work, results = Path(root) / "work", Path(root) / "results"
            stage(work, 1)
            trial = work / "trial-002"
            plan = json.dumps(dict(claim="unknown", method="Check persistence"))
            self.assertEqual(invoke(trial, "plan", source=plan).returncode, 0)
            submitted = invoke(trial, "submit", source=script)
            self.assertEqual(submitted.returncode, 0, submitted.stderr)
            collect(work, results)
            folder = results / "trial-002"
            run = json.loads((folder / "run.json").read_text())
            self.assertNotIn("workflow", next(iter(packets(results).values())))
            self.assertEqual(rerun(folder, "B", run), "match")
            log = run["events"][-1]["workflow"]
            self.assertTrue(reviewed_choice(log, run["answer"]))
            for field in ("p", "q", "mae", "baseline_mae"):
                self.assertFalse(reviewed_choice(log, {**run["answer"], field: 99}), field)
            audited = [e for e in log if e["kind"] == "audit"]
            self.assertEqual(
                [e["data"]["triggers"] for e in audited], [["recheck"], ["nomination"]]
            )
            for entry in log:
                if entry["kind"] in ("screen", "audit"):
                    incomplete = [e for e in log if e is not entry]
                    self.assertFalse(reviewed_choice(incomplete, run["answer"]))
            for gate in ("hypothesis", "experiment", "evidence", "selection"):
                for change in (dict(level=5), dict(refs=[None])):
                    with self.subTest(stage=gate, review=change):
                        altered = deepcopy(log)
                        review = next(
                            event["data"]
                            for event in reversed(altered)
                            if event["kind"] in ("screen", "audit")
                            and event["data"]["stage"] == gate
                        )
                        review["result"].update(change)
                        self.assertFalse(reviewed_choice(altered, run["answer"]))
            for change in (
                dict(valid=False),
                dict(eligible=False),
                dict(criteria=[]),
            ):
                with self.subTest(assessment=change):
                    altered = deepcopy(log)
                    for event in altered:
                        if "assessment" in event["data"]:
                            event["data"]["assessment"].update(change)
                    self.assertFalse(reviewed_choice(altered, run["answer"]))
            for change in (dict(passed=False), dict(actual=1), dict(threshold=1)):
                with self.subTest(criterion=change):
                    altered = deepcopy(log)
                    if "threshold" in change:
                        altered[0]["data"]["objective"]["criteria"][0].update(change)
                    for event in altered:
                        if "assessment" in event["data"]:
                            event["data"]["assessment"]["criteria"][0].update(change)
                    self.assertFalse(reviewed_choice(altered, run["answer"]))
            for change in (
                dict(level=4),
                dict(check=" "),
                dict(counterevidence=""),
                dict(checks={}),
                dict(scope=""),
                dict(rival="fake"),
            ):
                with self.subTest(approval=change):
                    altered = deepcopy(log)
                    altered[-2]["data"]["result"].update(change)
                    self.assertFalse(reviewed_choice(altered, run["answer"]))
            del run["events"][-1]["workflow"]
            (folder / "run.json").write_text(json.dumps(run))
            self.assertIn("workflow", evaluate(results, {})[0][1]["failed_checks"])
            (folder / "solve.py").write_text(f"print({json.dumps(run['answer'])!r})")
            self.assertEqual(rerun(folder, "B", run), "invalid_workflow")

"""Drive the reviewed workflow one external decision at a time."""

from importlib.util import find_spec
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.journal import Journal
from leanresearch.checkpoints import solution
from tests.reviewed_cases import OBJECTIVE, PROBLEM, approve, audit, measure, policy


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class StudyTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.experiment = Mock(return_value={"error": 2})
        self.measure = Mock(side_effect=measure)
        self.confirm = Mock(return_value={"accept": True})

    def study(self, run_id="trial", **settings):
        from leanresearch.reviewed import Study

        return Study(
            self.db,
            run_id,
            objective=OBJECTIVE,
            tools=dict(experiment=self.experiment, measure=self.measure),
            confirm=self.confirm,
            search_online=False,
            **settings,
        )

    def test_example_reopens_and_answers_the_audit_in_separate_processes(self):
        command = [sys.executable, "-m", "examples.pending_review", "--db", str(self.db)]

        def run(*args, reply=None):
            output = subprocess.check_output([*command, *args], input=reply, text=True)
            return json.loads(output)

        packet = run("start")
        self.assertEqual(packet, run("pending"))
        self.assertEqual((packet["role"], packet["stage"]), ("audit", "selection"))
        rules = packet["view"]["requirements"]

        def finding(key, text, *refs):
            return dict(statement=rules[key], passed=True, check=text, refs=list(refs))

        reply = dict(
            checks=dict(
                objective=finding(
                    "objective",
                    "This compares drift with repeating the latest reading.",
                    "design.protocol",
                ),
                acceptance=finding(
                    "acceptance",
                    "Error fell from 5 to 3.",
                    "measurement.value",
                    "measurement.reference",
                ),
                constraints=finding(
                    "constraints", "Only one previous reading is used.", "design.inputs"
                ),
                implementation=finding(
                    "implementation",
                    "Add one on each of four transitions.",
                    "design.inputs",
                    "design.protocol",
                ),
            ),
            level=0,
            refs=["objective.success", "measurement.value", "measurement.reference"],
            check="Total error fell from 5 to 3.",
            counterevidence="Error rose on the falling transition.",
            scope="These four transitions only.",
        )
        result = run("submit", packet["id"], reply=json.dumps(reply))
        self.assertEqual(result, dict(status="unconfirmed", nomination="drift"))
        rows = Journal(self.db).entries("drift")
        self.assertEqual([row["kind"] for row in rows].count("experiment"), 1)
        self.assertEqual(rows[packet["step"]]["data"]["result"], reply)

    def test_external_decisions_match_inline_packets_and_outcome(self):
        packets = []

        def record(role, callback):
            def answer(name, view):
                reply = callback(name, view)
                packets.append((role, name, view, reply))
                return reply

            return answer

        callbacks = dict(policy=policy, screen=approve, audit=audit)
        inline = {role: record(role, fn) for role, fn in callbacks.items()}
        expected = self.study("inline", audit_rate=1, **inline).start()
        self.assertEqual(expected["status"], "recommended")
        for tool in (self.experiment, self.measure, self.confirm):
            tool.reset_mock()

        study = self.study(audit_rate=1, pause=True)
        result = study.start()
        seen = set()
        for role, name, view, reply in packets:
            self.assertEqual(result["status"], "paused")
            work = study.pending()
            self.assertNotIn(work["id"], seen)
            seen.add(work["id"])
            self.assertEqual(work["step"], result["callbacks"] + 1)
            self.assertEqual(work["role"], role)
            self.assertEqual(work["phase"] if role == "policy" else work["stage"], name)
            self.assertEqual(work["view"], view)
            if role == "audit":
                self.assertFalse({"verdict", "selection_reason", "leads"} & view.keys())
                study = self.study(audit_rate=1, pause=True)
                self.assertEqual(study.resume()["status"], "paused")
                self.assertEqual(study.pending(), work)
            result = study.submit(work["id"], reply)

        self.assertEqual(result["status"], "paused")
        self.assertEqual(result["nomination"], "reverse")
        self.assertIsNone(study.pending())
        with self.assertRaises(ValueError):
            study.submit(work["id"], reply)
        self.confirm.assert_not_called()
        result = study.resume()
        for key in ("status", "nomination", "completed", "dossiers", "callbacks", "confirmation"):
            self.assertEqual(result[key], expected[key], key)
        self.assertEqual(study.resume(), result)
        for tool in (self.experiment, self.measure, self.confirm):
            tool.assert_called_once()

    def test_request_belongs_to_one_run_and_one_decision(self):
        first, other = self.study(), self.study("other")
        first.start()
        other.start()
        request, unrelated = first.pending(), other.pending()
        self.assertNotEqual(request["id"], unrelated["id"])
        reply = policy(request["phase"], request["view"])
        with self.assertRaises(ValueError):
            other.submit(request["id"], reply)
        self.assertEqual(other.pending(), unrelated)
        first.submit(request["id"], reply)
        current = first.pending()
        self.assertEqual(current["phase"], "discover")
        with self.assertRaises(ValueError):
            first.submit(request["id"], reply)
        self.assertEqual(first.pending(), current)
        self.experiment.assert_not_called()

    def test_problem_and_objective_can_reopen_the_same_run_without_repeating_work(self):
        from leanresearch.reviewed import Study

        def reopen(problem):
            return Study(
                self.db,
                "trial",
                problem=problem,
                tools=dict(experiment=self.experiment, measure=self.measure),
                policy=policy,
                screen=approve,
                audit=audit,
                confirm=self.confirm,
                search_online=False,
            )

        paused = self.study(policy=policy, screen=approve, audit=audit, pause=True).start()
        self.assertIsNone(paused["solution"])
        self.assertIsNone(solution(self.db, "trial"))
        with self.assertRaisesRegex(ValueError, "incompatible"):
            reopen(dict(PROBLEM, acceptance="Relax the rule")).resume()
        result = reopen(PROBLEM).resume()
        self.assertEqual(result["solution"]["problem"], PROBLEM)
        self.assertEqual(result["solution"], solution(self.db, "trial"))
        self.experiment.assert_called_once()
        self.confirm.assert_called_once()

    def test_origin_and_effective_evidence_review_survive_selection_unchanged(self):
        from copy import deepcopy
        from leanresearch.solution import checked_steps

        result = self.study(policy=policy, screen=approve, audit=audit, audit_rate=1).start()
        entries = Journal(self.db).entries("trial")
        for stage in ("discovery", "evidence", "verdict"):
            copy = deepcopy(entries)
            if stage == "discovery":
                row = next(e["data"] for e in copy if e["kind"] == "discover")
                row["result"]["proposals"][0]["idea"] = "Use future readings."
            else:
                row = next(
                    e["data"]
                    for e in copy
                    if e["kind"] == "audit" and e["data"]["stage"] == "evidence"
                )
                if stage == "verdict":
                    row["result"].update(level=5, concern="The comparison is invalid.")
                else:
                    row["result"]["prediction"] = "refuted"
            with self.subTest(stage=stage), self.assertRaises(ValueError):
                checked_steps(result, copy)

    def test_modified_experiment_is_stopped_before_the_evaluator_sees_it(self):
        study = self.study(policy=policy, screen=approve, audit=audit, pause=True)
        self.assertEqual(study.start()["status"], "paused")
        with sqlite3.connect(self.db) as db:
            rowid, data = db.execute(
                "SELECT id,data FROM evidence WHERE run='trial' AND kind='experiment'"
            ).fetchone()
            altered = dict(json.loads(data), result={"error": 505})
            db.execute("UPDATE evidence SET data=? WHERE id=?", (json.dumps(altered), rowid))
        with self.assertRaisesRegex(ValueError, "measurement"):
            study.resume()
        self.confirm.assert_not_called()

    def test_reopened_checkpoint_needs_matching_evidence_to_export(self):
        confirmed = self.study(policy=policy, screen=approve, audit=audit).start()
        self.assertTrue(confirmed["solution"])
        assessment = confirmed["dossiers"]["reverse"]["assessment"]
        with sqlite3.connect(self.db) as db:
            for kind, field, changed in [
                ("audit", "proposal", "other"),
                ("audit", "assessment", dict(assessment, valid=False, eligible=False)),
                ("audit", "assessment", dict(assessment, eligible=1)),
                ("selection", "nomination", "other"),
                ("selection", "reason", "No candidate qualified"),
                ("confirmation", "accept", "yes"),
                ("experiment", "inputs", {"lag": 99}),
                (
                    "experiment",
                    "result",
                    {"error": 505, "artifact": {"path": "other.py", "sha256": "a" * 64}},
                ),
                ("measure", "result", {"value": 0}),
            ]:
                rowid, data = db.execute(
                    "SELECT id,data FROM evidence WHERE run=? AND kind=? ORDER BY id DESC LIMIT 1",
                    ("trial", kind),
                ).fetchone()
                with self.subTest(kind=kind, field=field, changed=changed):
                    db.execute(
                        "UPDATE evidence SET data=? WHERE id=?",
                        (json.dumps({**json.loads(data), field: changed}), rowid),
                    )
                    db.commit()
                    with self.assertRaises(ValueError):
                        solution(self.db, "trial")
                    db.execute("UPDATE evidence SET data=? WHERE id=?", (data, rowid))
                    db.commit()

    def test_cannot_qualify_a_required_condition_during_or_before_selection(self):
        for stage in ("selection", "evidence"):

            def review(phase, view):
                reply = audit(phase, view)
                if phase == stage:
                    reply.update(
                        level=2,
                        claim=view["objective"]["success"],
                        concern="The required threshold was violated.",
                    )
                if phase == "selection" and stage == "evidence":
                    reply["responses"] = [
                        dict(
                            id=view["comments"][0]["id"],
                            resolution="qualified",
                            refs=["measurement.value"],
                            reason="Report the shortfall as a caveat.",
                        )
                    ]
                return reply

            result = self.study(
                stage,
                policy=policy,
                screen=lambda phase, view: review(phase, view),
                audit=review,
                audit_rate=0,
            ).start()
            self.assertIsNone(result["solution"])
            self.assertIn("mandatory", result["reason"])
        self.confirm.assert_not_called()

    def test_portable_artifact_and_requirement_checks_survive_export(self):
        from leanresearch.reviewed import Study
        from leanresearch.solution import proposal

        artifact = dict(path="pilot/predict.py", sha256="a" * 64)
        self.experiment.return_value["artifact"] = dict(artifact, unrelated="private")
        rule = "Only use lag two."

        def check(stage, view):
            reply = audit(
                stage,
                dict(
                    view, requirements={k: v for k, v in view["requirements"].items() if k != "lag"}
                )
                if "requirements" in view
                else view,
            )
            if stage == "selection":
                reply["checks"]["lag"] = dict(
                    statement=rule,
                    passed=view["design"]["inputs"] == {"lag": 2},
                    check="The predictor reads only lag two.",
                    refs=["design.inputs.lag"],
                )
            return reply

        study = Study(
            self.db,
            "trial",
            problem=dict(PROBLEM, requirements={"lag": rule}),
            tools=dict(experiment=self.experiment, measure=self.measure),
            search_online=False,
            confirm=self.confirm,
            policy=policy,
            screen=approve,
            audit=check,
            audit_rate=0,
        )
        result = study.start()
        self.assertEqual(result["status"], "recommended", result["reason"])
        packet = solution(self.db, "trial")
        self.assertEqual(packet["implementation"]["artifact"], artifact)
        self.assertEqual(packet["checks"]["lag"]["refs"], ["design.inputs.lag"])
        self.assertNotIn("private", str(packet))
        del result["dossiers"]["reverse"]["selection_review"]["checks"]
        self.assertIsNone(proposal("trial", result, Journal(self.db).entries("trial")))

    def test_external_corrections_keep_the_step_and_replace_the_id(self):
        study = self.study(screen=approve, audit_rate=0)
        study.start()
        work = study.pending()
        study.submit(work["id"], {})
        corrected = study.pending()
        self.assertIn("error", corrected)
        self.assertEqual(corrected["step"], work["step"])
        self.assertEqual(corrected["view"], work["view"])
        self.assertNotEqual(corrected["id"], work["id"])
        while corrected["role"] == "policy":
            study.submit(corrected["id"], policy(corrected["phase"], corrected["view"]))
            corrected = study.pending()
        self.assertEqual(corrected["role"], "audit")
        self.assertNotIn("previous", corrected)
        reply = audit(corrected["stage"], corrected["view"])
        study.submit(corrected["id"], {**reply, "refs": ["objective.success"]})
        retry = study.pending()
        self.assertIn("measurement.value", retry["error"])
        self.assertEqual(retry["view"], corrected["view"])
        self.assertNotIn("selection_reason", retry["view"])
        with self.assertRaises(ValueError):
            study.submit(corrected["id"], reply)
        final = study.submit(retry["id"], reply)
        self.assertEqual(final["status"], "recommended")
        rows = Journal(self.db).entries("trial")
        for packet in (work, corrected):
            record = rows[packet["step"]]["data"]
            self.assertEqual(record["invalid_attempts"][0]["request_id"], packet["id"])
        self.experiment.assert_called_once()
        self.measure.assert_called_once()
        self.confirm.assert_called_once()

    def test_interruption_after_submit_cannot_consume_a_second_answer(self):
        record = Journal.record
        settings = dict(policy=policy, screen=approve, audit_rate=0)

        def interrupt(journal, run, kind, label, data):
            if kind != "audit" or run == "after":
                record(journal, run, kind, label, data)
            if kind == "audit":
                raise RuntimeError("interrupted")

        for run in ("before", "after"):
            with self.subTest(journal_insert=run):
                self.experiment.reset_mock()
                self.confirm.reset_mock()
                study = self.study(run, **settings)
                work = study.start()["pending"]
                reply = audit(work["stage"], work["view"])
                with patch.object(Journal, "record", interrupt), self.assertRaisesRegex(
                    RuntimeError, "interrupted"
                ):
                    study.submit(work["id"], reply)
                reopened = self.study(run, **settings)
                challenge = dict(level=4, concern="Wrong denominator", refs=["measurement.value"])
                with self.assertRaisesRegex(ValueError, "recover"):
                    reopened.submit(work["id"], challenge)
                with self.assertRaisesRegex(ValueError, "recover"):
                    reopened.pending()
                self.confirm.assert_not_called()
                self.assertEqual(reopened.resume()["status"], "recommended")
                self.assertIsNone(reopened.pending())
                (saved,) = [e for e in Journal(self.db).entries(run) if e["kind"] == "audit"]
                self.assertEqual(saved["data"]["result"], reply)
                self.experiment.assert_called_once()
                self.confirm.assert_called_once()

    def test_external_timing_includes_rejected_work_across_restarts(self):
        settings = dict(policy=policy, screen=approve, audit_rate=0)
        with patch("leanresearch.telemetry.now", return_value=1000):
            first = self.study(**settings).start()["pending"]
        reply = audit(first["stage"], first["view"])
        study = self.study(**settings)
        with patch("leanresearch.telemetry.now", return_value=1010):
            for value in (True, -1, float("nan"), 10001):
                with self.assertRaises(ValueError):
                    study.submit(first["id"], reply, execution_ms=value)
            self.assertEqual(study.pending(), first)
            paused = study.submit(first["id"], {}, execution_ms=2000)
        rejected = paused["timing"]["audit"]
        self.assertEqual(rejected["execution_ms"], 2000)
        self.assertEqual(rejected["waiting_ms"], 8000)
        with patch("leanresearch.telemetry.now", return_value=1015):
            result = self.study(**settings).submit(paused["pending"]["id"], reply)
        self.assertEqual(result["audit_summary"]["elapsed_ms"], 15000)
        timing = result["timing"]["audit"]
        self.assertEqual(timing["attempts"], 2)
        self.assertEqual(timing["external"], 2)
        self.assertEqual(timing["turnaround_ms"], 15000)
        self.assertIsNone(timing["execution_ms"])
        self.assertIsNone(timing["waiting_ms"])
        trial = result["timing"]["experiment"]
        self.assertEqual(trial["execution_ms"], trial["turnaround_ms"])
        self.assertEqual(trial["waiting_ms"], 0)
        self.assertNotIn("timing", self.confirm.call_args.args[0])
        self.assertEqual(study.resume()["timing"], result["timing"])
        event = Journal(self.db).entries("trial")[first["step"]]["data"]
        self.assertEqual(event["timing"]["dispatched_at"], 1010)
        self.assertEqual(event["invalid_attempts"][0]["timing"]["waiting_ms"], 8000)

    def test_resume_finishes_a_task_write_after_a_failed_checkpoint(self):
        from langgraph.checkpoint.sqlite import SqliteSaver

        study = self.study()
        study.start()
        work = study.pending()
        with patch.object(SqliteSaver, "put", side_effect=RuntimeError("power loss")):
            with self.assertRaisesRegex(RuntimeError, "power loss"):
                study.submit(work["id"], policy(work["phase"], work["view"]))
        self.assertEqual(self.study().resume()["status"], "paused")
        self.assertEqual(study.pending()["phase"], "discover")
        self.assertEqual(
            [e["kind"] for e in Journal(self.db).entries("trial")], ["research", "reconnaissance"]
        )

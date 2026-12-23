"""Run independent experiments from one persisted decision."""

from contextlib import closing
from contextvars import ContextVar
from functools import partial
from importlib.util import find_spec
from pathlib import Path
import sqlite3
import tempfile
from threading import Barrier, Lock
import unittest
from unittest.mock import Mock, patch

from examples import branch_study as demo
from leanresearch.journal import Journal
from leanresearch.reviewed import Study, run_branches
from tests.workflow_contracts import altered


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class BranchTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(side_effect=demo.experiment)
        self.confirm = Mock(return_value={"accept": True})
        self.audit = Mock(side_effect=demo.audit)
        self.measure = Mock(side_effect=demo.measure)

        def screen(stage, view):
            result = demo.screen(stage, view)
            if stage == "plan":
                result["refs"][0] = "facts." + view["proposal"]["observation"]
            return result

        self.settings = dict(
            objective=demo.OBJECTIVE,
            tools=dict(experiment=self.trial, measure=self.measure),
            screen=screen,
            audit=self.audit,
            audit_rate=0,
            search_online=False,
            interactive=True,
        )
        self.root = Study(self.db, "root", **self.settings, confirm=self.confirm)
        packet = self.root.start()["pending"]
        for phase in ("reconnaissance", "discover"):
            reply = demo.policy(phase, packet["view"])
            packet = self.root.submit(packet["id"], reply)["pending"]
        self.assertEqual(packet["phase"], "prioritize")
        self.request = packet
        self.point = self.root.history()[-1]["id"]

    def fork(self, name, model):
        return self.root.fork(self.point, name, policy=partial(demo.policy, model=model))

    def test_import_a_research_handoff_as_exploratory_evidence(self):
        root = Study(self.db, "research", **self.settings, research_only=True)
        packet = root.start()["pending"]
        for phase in ("reconnaissance", "discover"):
            packet = root.submit(packet["id"], demo.policy(phase, packet["view"]))["pending"]

        def choose(phase, view):
            if view.get("completed"):
                return dict(
                    next="finish",
                    reason="A smaller drift could limit overshoot.",
                    directions=[dict(id="full", next_test="Compare half the estimated drift.")],
                )
            return demo.policy(phase, view, model="full")

        child = root.fork(root.history()[-1]["id"], "research-child", policy=choose)
        self.assertEqual(child.resume()["status"], "handoff")
        result = root.aggregate(["research-child"])
        (fact,) = result["branch_facts"]
        self.assertTrue(result["facts"][fact]["exploratory"])
        self.assertEqual(result["facts"][fact]["source"]["proposal"], "full")
        self.assertFalse(result["completed"])

    def test_priority_can_change_on_failed_criteria_and_consume_the_evidence_once(self):
        rule = dict(field="coverage", op="==", threshold=1)
        objective = dict(demo.OBJECTIVE, criteria=[rule])
        root = Study(self.db, "coverage", **{**self.settings, "objective": objective})
        packet = root.start()["pending"]
        reply = demo.policy("reconnaissance", packet["view"])
        packet = root.submit(packet["id"], reply)["pending"]
        ideas = [
            dict(id=k, observation="trace", mechanism=f"Add {v}", prediction="Less error")
            for k, v in demo.DRIFT.items()
        ]
        root.submit(packet["id"], dict(hypotheses=ideas))
        self.measure.side_effect = lambda v: dict(
            demo.measure(v), coverage=0.5 if v["proposal"]["id"] == "full" else 1
        )

        def choose(phase, view, model):
            decision = demo.policy(phase, view, model=model)
            if not view["completed"]:
                decision.update(shortlist=[model], falsifier="No advantage over repeat")
            return decision

        point = root.history()[-1]["id"]
        branches = [root.fork(point, k, policy=partial(choose, model=k)) for k in demo.DRIFT]
        run_branches(branches)
        decision = root.aggregate(demo.DRIFT.keys())["pending"]
        view = decision["view"]
        scores = [view["facts"][k] for k in view["changes"][-1]["facts"]]
        self.assertTrue(all(item["meets_rule"] for item in scores))
        self.assertEqual(min(scores, key=lambda item: item["value"])["source"]["proposal"], "full")
        (pick,) = [item["source"]["proposal"] for item in scores if item["criteria"][0]["passed"]]
        self.assertEqual(pick, "damped")
        outcome = root.submit(decision["id"], choose("prioritize", view, pick))
        self.assertEqual(list(outcome["completed"]), ["damped"])
        changes = outcome["pending"]["view"]["changes"]
        self.assertFalse(any(c["kind"] == "branch_evidence" for c in changes))

    def test_compare_persisted_measurements_then_require_a_parent_trial(self):
        branches = [self.fork("a.full", "full"), self.fork("b", "damped")]
        results = run_branches(branches)
        results["b"]["completed"]["damped"]["value"] = -100
        before = self.root.inspect(self.point)
        result = self.root.aggregate(["b", "a.full"])
        packet = result["pending"]
        self.assertNotEqual(packet["id"], self.request["id"])
        self.assertEqual(packet["step"], self.request["step"])
        self.assertEqual(self.root.inspect(self.point), before)
        self.assertFalse(result["completed"])
        self.assertFalse(result["trials"])
        self.assertNotIn("experiment", result["timing"])
        view = packet["view"]
        change = view["changes"][-1]
        self.assertEqual(change["kind"], "branch_evidence")
        facts = {k: view["facts"][k] for k in change["facts"]}
        self.assertEqual([v["value"] for v in facts.values()], [3, 4])
        for item in facts.values():
            src = item["source"]
            rows = Journal(self.db).entries(src["run_id"])
            self.assertEqual(rows[src["experiment_step"]]["kind"], "experiment")
            self.assertEqual(rows[src["measure_step"]]["data"]["result"]["value"], item["value"])
            self.assertEqual(src["fork_id"], self.point)
            self.assertTrue(item["exploratory"])
            self.assertFalse(
                {"errors", "assessment", "nomination", "comments", "timing"} & item.keys()
            )
        with self.assertRaises(ValueError):
            self.root.submit(self.request["id"], {})
        reopened = Study(self.db, "root", **self.settings, confirm=self.confirm)
        self.assertEqual(reopened.aggregate(["a.full", "b"])["pending"], packet)
        rejected = reopened.submit(
            packet["id"], dict(next="finish", nomination="full", reason="Branch won")
        )
        retry = rejected["pending"]
        self.assertIn("eligible experiment", retry["error"])
        self.confirm.assert_not_called()
        best = min(facts.values(), key=lambda item: item["value"])["source"]["proposal"]
        reply = demo.policy("prioritize", retry["view"], model=best)
        later = reopened.submit(retry["id"], reply)["pending"]
        self.assertEqual(
            Journal(self.db).entries("root")[packet["step"]]["data"]["branch_evidence"], facts
        )
        ready = reopened.submit(later["id"], demo.policy("prioritize", later["view"], model=best))
        self.assertEqual(ready["status"], "recommended")
        self.assertEqual(ready["trials"].keys(), {"full"})
        self.assertEqual(ready["audit_summary"]["calls"], 1)
        self.assertEqual(self.trial.call_count, 3)
        self.confirm.assert_called_once()

    def test_aggregate_rejects_mixed_incomplete_and_stale_sources_atomically(self):
        other_point = next(p["id"] for p in self.root.history() if p["next"] == "discover")
        wrong = self.root.fork(other_point, "earlier", policy=partial(demo.policy, model="full"))
        wrong.resume()
        self.fork("finished", "full").resume()
        self.root.fork(self.point, "waiting").resume()
        self.root.fork(self.point, "failed", policy=lambda *_: {}).resume()
        before = self.root.history()
        for invalid in ("earlier", "unknown", "root", "waiting", "failed", "finished"):
            with self.assertRaises(ValueError):
                self.root.aggregate(["finished", invalid])
            self.assertEqual(self.root.history(), before)
            self.assertEqual(self.root.pending(), self.request)
        self.root.submit(self.request["id"], dict(next="discover", reason="Reconsider"))
        with self.assertRaises(ValueError):
            self.root.aggregate(["finished"])

    def test_loss_drives_discovery_and_challenge_until_its_source_is_withdrawn(self):
        trial = demo.policy("prioritize", self.request["view"], model="full")
        choice = self.root.submit(self.request["id"], trial)["pending"]
        self.root.submit(choice["id"], dict(next="discover", reason="Explain the remaining error"))

        def reverse(phase, view):
            if phase == "discover":
                return dict(
                    proposals=[
                        dict(
                            id="reverse",
                            observation="result_full",
                            idea="Subtract one",
                            prediction="Lower error on reversals",
                            falsifier="No advantage",
                        )
                    ]
                )
            if "reverse" in view["completed"]:
                return dict(next="finish", reason="Worse than repeat")
            return dict(
                next="reverse",
                reason="Test a reversal",
                formalization=dict(domain="Trace", claim="Reverse wins", empirical="Check errors"),
                design=dict(control="repeat", protocol="Four transitions", inputs={"add": -1}),
            )

        self.measure.side_effect = lambda v: dict(demo.measure(v), private="child only")
        child = self.root.fork(self.root.history()[-1]["id"], "loss", policy=reverse)
        self.assertEqual(child.resume()["status"], "retained")
        packet = self.root.aggregate(["loss"])["pending"]
        facts = packet["view"]["facts"]
        (key,) = facts.keys() - {"trace", "result_full"}
        self.assertFalse(facts[key]["meets_rule"])
        self.assertNotIn("private", facts[key])
        idea = dict(
            id="switch", observation=key, mechanism="Detect reversals", prediction="Reduce error"
        )
        pick = self.root.submit(packet["id"], dict(hypotheses=[idea]))["pending"]
        self.assertEqual(pick["view"]["hypotheses"]["switch"]["observation"], key)
        self.audit.side_effect = lambda *_: dict(
            level=4, concern="Recheck the comparison", refs=[f"facts.{key}.value"]
        )
        reply = dict(next="finish", nomination="full", reason="Best so far")
        objection = self.root.submit(pick["id"], reply)["pending"]
        self.assertEqual(objection["phase"], "argue")
        self.assertFalse(self.audit.call_args.args[1]["alternatives"])
        defer = dict(route="defer", impact="Withhold score", test="Collect more data")
        result = self.root.submit(objection["id"], defer)
        self.assertNotIn(key, result["facts"])
        self.assertEqual(result["hypotheses"]["switch"]["status"], "withdrawn")
        self.confirm.assert_not_called()

    def test_late_sibling_and_recovery_of_committed_parent_reply(self):
        left, right = self.fork("left", "full"), self.fork("right", "damped")
        left.resume()
        first = self.root.aggregate(["left"])["pending"]
        right.resume()
        second = self.root.aggregate(["left", "right"])["pending"]
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(len(second["view"]["changes"][-1]["facts"]), 2)
        save = Journal.record

        def interrupt(journal, *args):
            save(journal, *args)
            raise RuntimeError("interrupted after write")

        with patch.object(Journal, "record", interrupt), self.assertRaises(RuntimeError):
            self.root.submit(second["id"], dict(next="discover", reason="Explain the difference"))
        with self.assertRaises(ValueError):
            self.root.aggregate(["left"])
        result = self.root.resume()
        self.assertEqual(result["pending"]["phase"], "discover")
        self.assertEqual(result["facts"], second["view"]["facts"])
        self.assertEqual(self.trial.call_count, 2)

    def test_import_cannot_replace_a_submitted_choice_awaiting_recovery(self):
        self.fork("late", "full").resume()
        choice = dict(next="discover", reason="Consider a third rule")
        with patch.object(Journal, "record", side_effect=RuntimeError("interrupted")):
            with self.assertRaisesRegex(RuntimeError, "interrupted"):
                self.root.submit(self.request["id"], choice)
        with self.assertRaises(ValueError):
            self.root.aggregate(["late"])
        pending = self.root.resume()["pending"]
        self.assertEqual(pending["phase"], "discover")
        self.assertEqual(pending["view"]["facts"], self.request["view"]["facts"])
        self.assertEqual(self.root.resume()["pending"], pending)
        self.trial.assert_called_once()

    def test_branch_from_a_refreshed_request_survives_another_late_sibling(self):
        first, late = self.fork("first", "full"), self.fork("late", "damped")
        first.resume()
        self.root.aggregate(["first"])
        refreshed = self.root.history()[-1]["id"]
        follow_up = self.root.fork(
            refreshed, "follow-up", policy=partial(demo.policy, model="full")
        )
        late.resume()
        self.root.aggregate(["late"])
        follow_up.resume()

        packet = self.root.aggregate(["follow-up"])["pending"]
        facts = packet["view"]["facts"]
        sources = {
            facts[k]["source"]["run_id"]: facts[k]["source"]["fork_id"]
            for k in packet["view"]["changes"][-1]["facts"]
        }
        self.assertEqual(sources, {"first": self.point, "late": self.point, "follow-up": refreshed})
        self.assertEqual(packet["step"], self.request["step"])
        self.assertEqual(self.root.aggregate(["follow-up"])["pending"], packet)
        self.root.submit(packet["id"], dict(next="discover", reason="Investigate a new mechanism"))
        with self.assertRaises(ValueError):
            self.root.aggregate(["follow-up"])

    def test_nested_finding_is_traced_by_source_even_when_local_names_collide(self):
        self.root.submit(self.request["id"], dict(next="discover", reason="Try alternatives"))
        point = self.root.history()[-1]["id"]
        child = self.root.fork(point, "child")

        def explore(phase, view, model):
            if phase == "discover":
                return dict(proposals=[])
            return demo.policy(phase, view, model=model)

        peer = self.root.fork(point, "peer", policy=partial(explore, model="full"))
        nested = child.fork(
            child.history()[-1]["id"], "nested", policy=partial(explore, model="damped")
        )
        peer.resume()
        nested.resume()
        with self.assertRaisesRegex(ValueError, "child of this decision"):
            self.root.aggregate(["nested"])
        first = self.root.aggregate(["peer"])
        packet = child.aggregate(["nested"])["pending"]
        (key,) = packet["view"]["facts"].keys() - {"trace"}
        self.assertIn(key, first["facts"])
        proposal = dict(
            id="retry",
            observation=key,
            idea="Repeat damped drift",
            prediction="Lower error",
            falsifier="No advantage",
        )
        choice = child.submit(packet["id"], dict(proposals=[proposal]))["pending"]
        trial = demo.policy("prioritize", choice["view"], model="damped")
        trial["next"] = "retry"
        later = child.submit(choice["id"], trial)["pending"]
        child.submit(later["id"], dict(next="finish", reason="Comparison complete"))
        result = self.root.aggregate(["child"])
        (added,) = result["facts"].keys() - first["facts"].keys()
        self.assertEqual(result["facts"][added]["observation"], "trace")

    def test_branch_import_requires_the_recorded_trial_and_evidence_review(self):
        self.fork("trial", "full").resume()
        entries = Journal(self.db).entries("trial")
        trial = next(e for e in entries if e["kind"] == "experiment")
        review = next(
            e for e in entries if e["kind"] == "screen" and e["data"]["stage"] == "evidence"
        )
        for row, path, value in ((trial, "$.inputs.add", 17), (review, "$.result.level", 5)):
            with self.subTest(path=path), altered(self.db, row, path, value):
                with self.assertRaises(ValueError):
                    self.root.aggregate(["trial"])
                self.assertEqual(self.root.pending(), self.request)
        imported = self.root.aggregate(["trial"])
        (key,) = imported["branch_facts"]
        self.assertEqual(imported["facts"][key]["value"], 3)
        self.trial.assert_called_once()

    def test_overlap_with_limit_and_reuse_finished_siblings_in_input_order(self):
        active = peak = started = 0
        lock = Lock()
        barrier = Barrier(2, timeout=10)

        def experiment(add):
            nonlocal active, peak, started
            with lock:
                started += 1
                active += 1
                peak = max(peak, active)
                first_pair = started <= 2
            try:
                if first_pair:
                    barrier.wait()
                return demo.experiment(add)
            finally:
                with lock:
                    active -= 1

        self.trial.side_effect = experiment
        choices = {"z": "full", "a": "damped", "b": "full"}
        branches = [self.fork(name, model) for name, model in choices.items()]
        results = run_branches(branches, max_concurrency=2)
        self.assertEqual(list(results), list(choices))
        self.assertEqual(peak, 2)
        for name, model in choices.items():
            r = results[name]
            self.assertEqual(r["status"], "unconfirmed", r.get("reason"))
            self.assertEqual(list(r["completed"]), [model])
            self.assertEqual(r["nomination"], model)
            self.assertEqual(r["audit_summary"]["calls"], 1)
            self.assertEqual(r["branch_timing"]["experiment"]["attempts"], 1)
            self.assertNotIn("discover", r["branch_timing"])
        self.assertEqual(results, run_branches(branches))
        self.assertEqual(self.trial.call_count, 3)
        self.confirm.assert_not_called()
        self.assertEqual(self.root.pending(), self.request)
        self.assertEqual(len(Journal(self.db).entries("root")), 3)

    def test_interrupted_child_recovers_its_saved_experiment_independently(self):
        save = Journal.record

        def interrupt(journal, run_id, kind, *args):
            save(journal, run_id, kind, *args)
            if run_id == "first" and kind == "experiment":
                raise RuntimeError("interrupted after write")

        branches = [self.fork("first", "full"), self.fork("second", "damped")]
        with patch.object(Journal, "record", interrupt):
            results = run_branches(branches)
        self.assertEqual(results["first"]["status"], "interrupted")
        self.assertIn("interrupted after write", results["first"]["reason"])
        self.assertEqual(results["second"]["nomination"], "damped")
        repeated = run_branches(
            [
                Study(self.db, name, policy=partial(demo.policy, model=model), **self.settings)
                for name, model in [("first", "full"), ("second", "damped")]
            ]
        )
        self.assertEqual(repeated["first"]["nomination"], "full")
        self.assertEqual(repeated["second"], results["second"])
        self.assertEqual(self.trial.call_count, 2)

    def test_external_request_can_advance_without_a_stale_batch_snapshot(self):
        waiting = self.root.fork(self.point, "waiting")
        other = self.fork("other", "full")
        results = run_branches([waiting, other])
        packet = results["waiting"]["pending"]
        self.assertEqual(results["other"]["status"], "unconfirmed")
        self.assertEqual(run_branches([waiting])["waiting"]["pending"], packet)
        with self.assertRaises(ValueError):
            waiting.submit(self.request["id"], {})
        while packet:
            reply = demo.policy(packet["phase"], packet["view"], model="damped")
            packet = waiting.submit(packet["id"], reply).get("pending")
        repeated = run_branches([waiting, other])
        self.assertEqual(repeated["waiting"]["nomination"], "damped")
        self.assertNotIn("pending", repeated["waiting"])
        self.assertEqual(results["other"], repeated["other"])
        self.assertEqual(self.trial.call_count, 2)

    def test_invalid_batch_cannot_start_work(self):
        branch = self.fork("valid", "full")
        duplicate = Study(self.db, "valid", policy=demo.policy, **self.settings)
        other_point = next(p["id"] for p in self.root.history() if p["next"] == "discover")
        other = self.root.fork(other_point, "different")
        missing = Study(self.db, "missing", **self.settings)
        mismatch = Study(self.db, "valid", **self.settings)
        elsewhere = Study(self.db.with_name("elsewhere.db"), "another", **self.settings)
        for value in (0, -1, True, 1.5):
            with self.assertRaises(ValueError):
                run_branches([branch], max_concurrency=value)
        for siblings in (
            [],
            [branch, duplicate],
            [branch, self.root],
            [branch, other],
            [branch, missing],
            [branch, elsewhere],
            [mismatch],
        ):
            with self.assertRaises(ValueError):
                run_branches(siblings)
        self.trial.assert_not_called()
        self.assertFalse(self.db.with_name("elsewhere.db").exists())
        self.assertEqual(len(branch.history()), 1)

    def test_batch_resume_preserves_corrections_and_terminal_failures(self):
        self.audit.side_effect = lambda stage, view: {}
        review = self.fork("correct", "full")
        fail = Mock(side_effect=ValueError("invalid policy"))
        failed = self.root.fork(self.point, "failed", policy=fail)
        first = run_branches([review, failed])
        self.assertIn("pending_review", first["correct"])
        self.assertEqual(first["failed"]["status"], "failed")
        self.audit.side_effect = demo.audit
        self.assertEqual(run_branches([review, failed]), first)
        self.audit.assert_called_once()
        fail.assert_called_once()
        self.assertEqual(review.resume()["status"], "unconfirmed")
        self.trial.assert_called_once()

    def test_serial_limit_preserves_the_calling_thread(self):
        private = ContextVar("parent-only", default=None)
        token = private.set("private")
        self.addCleanup(private.reset, token)
        observed = []
        with closing(sqlite3.connect(":memory:")) as connection:

            def local(add):
                connection.execute("SELECT 1")
                observed.append(private.get())
                return demo.experiment(add)

            self.trial.side_effect = local
            results = run_branches(
                [self.fork("one", "full"), self.fork("two", "damped")], max_concurrency=1
            )
        self.assertEqual([r["nomination"] for r in results.values()], ["full", "damped"])
        self.assertEqual(observed, [None, None])
        self.assertEqual(private.get(), "private")

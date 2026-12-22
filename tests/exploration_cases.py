"""Policy-directed exploration, using the existing prioritization and branch boundaries."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
from threading import Barrier
import unittest
from unittest.mock import Mock, patch

from examples import branch_study as demo
from leanresearch.journal import Journal
from leanresearch.reviewed import Study, run_reviewed
from tests.reviewed_cases import approve
from tests.workflow_contracts import altered


def plan(view, names=("full", "damped")):
    return dict(
        reason="Test whether damping reduces overshoot enough to change the preferred rule.",
        explore=[demo.policy("prioritize", view, model=k) for k in names],
    )


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class ExplorationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(side_effect=demo.experiment)
        self.confirm = Mock(return_value=dict(accept=True))
        self.settings = dict(
            objective=demo.OBJECTIVE,
            tools=dict(experiment=self.trial, measure=demo.measure),
            screen=demo.screen,
            audit=demo.audit,
            audit_rate=0,
            search_online=False,
        )

    def parent(self, name="root", **opts):
        return Study(
            self.db,
            name,
            **{**self.settings, "confirm": self.confirm, "exploration_concurrency": 2, **opts},
        )

    def start(self, parent):
        pending = parent.start()["pending"]
        for phase in ("reconnaissance", "discover"):
            pending = parent.submit(pending["id"], demo.policy(phase, pending["view"]))["pending"]
        return pending

    def test_policy_compares_only_selected_candidates_and_retests_its_choice(self):
        views = []
        meeting = Barrier(2, timeout=15)

        def experiment(add):
            if self.trial.call_count <= 2:
                meeting.wait()
            return demo.experiment(add)

        def decide(phase, view):
            if phase == "discover":
                answer = demo.policy(phase, view)
                answer["proposals"].append(dict(answer["proposals"][0], id="spare"))
                return answer
            if phase != "prioritize":
                return demo.policy(phase, view)
            views.append(view)
            if not view["exploration"]["outcomes"]:
                return plan(view)
            scores = [
                fact
                for fact in view["facts"].values()
                if isinstance(fact, dict) and fact.get("exploratory")
            ]
            winner = min(scores, key=lambda f: f["value"])["source"]["proposal"]
            return demo.policy(phase, view, model=winner)

        self.trial.side_effect = experiment
        result = run_reviewed(
            self.db,
            "root",
            **self.settings,
            confirm=self.confirm,
            policy=decide,
            exploration_concurrency=2,
        )
        self.assertEqual(result["status"], "recommended", result.get("reason"))
        self.assertEqual(result["nomination"], "full")
        self.assertEqual(len(views), 3)
        self.assertEqual(views[1]["queue"], views[0]["queue"])
        self.assertFalse(views[1]["completed"])
        outcomes = views[1]["exploration"]["outcomes"]
        self.assertEqual(list(outcomes), ["full", "damped"])
        self.assertEqual(len(result["branch_facts"]), 2)
        self.assertEqual(result["timing"]["experiment"]["attempts"], 1)
        self.assertEqual(self.trial.call_count, 3)
        self.confirm.assert_called_once()
        entries = Journal(self.db).entries("root")
        self.assertEqual(entries[4]["data"]["exploration_outcomes"], outcomes)
        for key, row in outcomes.items():
            child = Journal(self.db).entries(row["run_id"])
            self.assertEqual(row["status"], "completed")
            self.assertEqual(child[-1]["kind"], "selection")
            self.assertIsNone(child[-1]["data"]["nomination"])
            self.assertEqual(
                [r["data"]["proposal"] for r in child if r["kind"] == "experiment"], [key]
            )

    def test_external_priority_is_refreshed_and_cannot_repeat_the_same_comparison(self):
        parent = self.parent()
        before = self.start(parent)
        reply = plan(before["view"])
        result = parent.submit(before["id"], reply)
        after = result["pending"]
        self.assertNotEqual(before["id"], after["id"])
        self.assertEqual(after["step"], before["step"] + 1)
        self.assertEqual(self.parent().resume()["pending"], after)
        self.assertEqual(parent.pending(), after)
        with self.assertRaises(ValueError):
            parent.submit(before["id"], reply)
        retry = parent.submit(after["id"], reply)["pending"]
        self.assertIn("already", retry["error"])
        self.assertEqual(self.trial.call_count, 2)
        self.confirm.assert_not_called()

    def test_validate_the_whole_comparison_before_running_any_experiment(self):
        for limit in (True, 0, -1, 1.5):
            with self.assertRaises(ValueError):
                self.parent(exploration_concurrency=limit)
        off = self.parent("off", exploration_concurrency=None)
        disabled = self.start(off)
        self.assertNotIn("exploration", disabled["view"])
        rejected = off.submit(disabled["id"], plan(disabled["view"]))["pending"]
        self.assertIn("disabled", rejected["error"])
        parent = self.parent()
        current = self.start(parent)
        valid = plan(current["view"])
        first, second = valid["explore"]
        for invalid in (
            dict(valid, next="finish"),
            dict(valid, explore=[first]),
            dict(valid, explore=[first, first]),
            dict(valid, explore=[first, dict(next="unknown")]),
            dict(valid, explore=[first, dict(next="finish")]),
            dict(valid, explore=[first, dict(second, design={})]),
            dict(valid, explore=[first, dict(second, shortlist=["damped"])]),
        ):
            current = parent.submit(current["id"], invalid)["pending"]
            self.assertIn("error", current)
            self.trial.assert_not_called()
        result = parent.submit(current["id"], valid)
        self.assertEqual(len(result["branch_facts"]), 2)
        self.assertEqual(self.trial.call_count, 2)

    def test_waiting_child_uses_its_own_request_and_completed_sibling_is_reused(self):
        self.settings["screen"] = lambda stage, view: (
            approve(stage, view)
            if stage in ("hypothesis", "experiment")
            else demo.screen(stage, view)
        )
        parent = self.parent()
        pending = self.start(parent)
        comparison = plan(pending["view"])
        comparison["explore"][1] = dict(next="damped")
        result = parent.submit(pending["id"], comparison)
        self.assertEqual(result["status"], "paused")
        self.assertIsNone(parent.pending())
        self.assertNotIn("pending", result)
        self.assertFalse(parent.history()[-1]["forkable"])
        self.assertEqual(parent.history()[-1]["status"], "paused")
        snapshot = parent.inspect(parent.history()[-1]["id"])
        self.assertEqual(snapshot["status"], "paused")
        self.assertEqual(snapshot["branch_ids"], list(result["branches"]))
        ready, waiting = result["branches"].values()
        self.assertEqual(ready["status"], "retained")
        name = next(k for k, r in result["branches"].items() if r is waiting)
        request = waiting["pending"]
        self.assertEqual(request["phase"], "formalize")
        self.assertEqual(request["view"]["proposal"]["id"], "damped")
        self.assertNotIn("exploration", request["view"])
        self.assertEqual(self.parent().resume()["branches"][name]["pending"], request)
        with self.assertRaises(ValueError):
            parent.submit(request["id"], {})
        with self.assertRaises(ValueError):
            parent.aggregate([name])
        self.trial.assert_called_once()
        child = Study(self.db, name, **self.settings)
        answer = child.submit(request["id"], dict(domain="Trace", claim="Test", verification={}))
        self.assertIn("error", answer["pending"])
        self.assertEqual(answer["pending"]["step"], request["step"])
        choice = demo.policy("prioritize", pending["view"], model="damped")
        design = child.submit(answer["pending"]["id"], choice["formalization"])["pending"]
        end = child.submit(design["id"], choice["design"])
        self.assertEqual(end["status"], "retained")
        self.assertEqual(len(self.parent().resume()["branch_facts"]), 2)
        self.assertEqual(self.trial.call_count, 2)
        self.confirm.assert_not_called()

    def test_recover_parent_request_and_interrupted_experiment_without_repetition(self):
        parent = self.parent()
        packet = self.start(parent)
        request = plan(packet["view"])
        record = Journal.record

        def stop(journal, run, kind, label, data):
            record(journal, run, kind, label, data)
            if run == "root" or (kind == "experiment" and data["proposal"] == "full"):
                raise RuntimeError("interrupted after write")

        with patch.object(Journal, "record", stop):
            with self.assertRaises(RuntimeError):
                parent.submit(packet["id"], request)
            self.trial.assert_not_called()
            paused = self.parent().resume()
        self.assertEqual(
            [r["status"] for r in paused["branches"].values()], ["interrupted", "retained"]
        )
        self.assertEqual(self.trial.call_count, 2)
        resumed = self.parent().resume()
        self.assertEqual(set(resumed["explored"]), {"full", "damped"})
        self.assertEqual(len(resumed["branch_facts"]), 2)
        self.assertEqual(len(Journal(self.db).entries("root")), 4)
        self.assertEqual(self.trial.call_count, 2)

    def test_no_score_still_returns_control_and_cannot_recurse(self):
        def refuse(stage, view):
            if view["proposal"]["id"] == "full":
                raise RuntimeError("unavailable reviewer")
            return dict(level=4, concern="An invalid comparison", refs=["design.inputs"])

        def policy(phase, view):
            if phase == "argue":
                return dict(
                    route="discover", impact="Abandon this test", test="Seek a different mechanism"
                )
            if phase == "prioritize":
                if view["exploration"]["outcomes"]:
                    return dict(next="finish", reason="No usable experiment")
                return plan(view)
            return demo.policy(phase, view)

        result = self.parent(screen=refuse, policy=policy).start()
        self.assertEqual(result["status"], "retained")
        self.assertEqual(result["explored"]["full"]["status"], "failed")
        self.assertEqual(result["explored"]["damped"]["status"], "rejected")
        self.assertNotIn("branch_facts", result)
        self.trial.assert_not_called()
        self.confirm.assert_not_called()

    def test_compare_from_a_live_shortlist_preserves_it_and_skips_shared_experiments(self):
        parent = self.parent()
        first = parent.start()["pending"]
        packet = parent.submit(first["id"], demo.policy("reconnaissance", first["view"]))["pending"]
        names = ["original", "full", "damped"]
        ideas = [
            dict(id=k, observation="trace", mechanism=f"Apply {k}", prediction="Less error")
            for k in names
        ]
        packet = parent.submit(packet["id"], dict(hypotheses=ideas))["pending"]
        initial = demo.policy("prioritize", packet["view"], model="full")
        initial.update(next="original", shortlist=names, falsifier="No advantage over repeat")
        priority = parent.submit(packet["id"], initial)["pending"]
        request = plan(dict(completed={}))
        invalid = parent.submit(priority["id"], request)["pending"]
        self.assertIn("falsifier", invalid["error"])
        for item in request["explore"]:
            item["falsifier"] = "No advantage over repeat"
        joined = parent.submit(invalid["id"], request)
        self.assertEqual(joined["shortlist"], ["full", "damped"])
        self.assertEqual(list(joined["dossiers"]), ["original"])
        self.assertEqual(list(joined["completed"]), ["original"])
        self.assertEqual(len(joined["branch_facts"]), 2)
        self.assertEqual(self.trial.call_count, 3)
        self.confirm.assert_not_called()

    def test_empirical_finding_requires_the_verification_that_licensed_its_trial(self):
        statement = dict(domain="Trace", claim="Bounded response")
        verify = Mock(return_value=dict(mode="exists", status="feasible", checked=statement))
        self.settings["tools"]["verification"] = verify

        def screen(stage, view):
            if stage == "hypothesis":
                return dict(level=0, refs=["facts.trace", "verification.status"], check="Feasible")
            return approve(stage, view)

        parent = self.parent(screen=screen)
        first = self.start(parent)
        branch = parent.fork(parent.history()[-1]["id"], "checked")
        choice = demo.policy("prioritize", first["view"], model="full")
        design = choice.pop("design")
        choice["formalization"] = dict(statement, verification={})
        pending = branch.submit(branch.resume()["pending"]["id"], choice)["pending"]
        end = branch.submit(pending["id"], design)["pending"]
        branch.submit(end["id"], dict(next="finish", reason="Return reviewed result"))

        row = next(e for e in Journal(self.db).entries("checked") if e["kind"] == "verification")
        with altered(self.db, row, "$.result.status", "infeasible"):
            with self.assertRaisesRegex(ValueError, "verification"):
                parent.aggregate(["checked"])
            self.assertEqual(parent.pending(), first)
        self.assertEqual(len(parent.aggregate(["checked"])["branch_facts"]), 1)
        verify.assert_called_once()
        self.trial.assert_called_once()

    def test_required_check_can_eliminate_one_arm_before_any_experiment_for_it(self):
        statement = dict(domain="Trace", claim="Bounded response")
        verify = Mock(
            return_value=dict(status="refuted", mode="prove", checked=statement, witness={"x": 4})
        )
        self.settings["tools"]["verification"] = verify

        parent = self.parent()
        packet = self.start(parent)
        request = plan(packet["view"])
        first = request["explore"][0]
        first["formalization"] = dict(statement, verification={})
        del first["design"]
        branches = parent.submit(packet["id"], request)["branches"]
        name, pending = next((k, v["pending"]) for k, v in branches.items() if "pending" in v)
        self.assertEqual(pending["phase"], "argue")
        branch = Study(self.db, name, **self.settings)
        branch.submit(pending["id"], dict(route="reject", impact="Bound refuted"))

        row = next(e for e in Journal(self.db).entries(name) if e["kind"] == "verification")
        with altered(self.db, row, "$.result.status", "proved"):
            with self.assertRaisesRegex(ValueError, "verification"):
                parent.resume()
        choice = parent.resume()["pending"]
        result = parent.submit(choice["id"], dict(next="finish", reason="Need fresh data"))
        self.assertEqual(result["status"], "retained")
        self.assertEqual(result["explored"]["full"]["status"], "rejected")
        self.assertEqual(result["explored"]["full"]["verification"], "refuted")
        self.assertEqual(result["explored"]["full"]["checked"], statement)
        self.assertEqual(result["explored"]["damped"]["status"], "completed")
        verify.assert_called_once()
        self.trial.assert_called_once_with(add=0.5)
        self.assertEqual(len(result["branch_facts"]), 1)
        self.confirm.assert_not_called()

        point = next(p for p in reversed(parent.history()) if p["next"] == "prioritize")
        branch = parent.fork(point["id"], "follow-up", policy=None)
        packet = branch.resume()["pending"]
        comparison = packet["view"]["exploration"]
        self.assertEqual(comparison["outcomes"], result["explored"])
        self.assertEqual(comparison["max_concurrency"], 0)
        rejected = branch.submit(packet["id"], plan(packet["view"]))["pending"]
        self.assertIn("disabled", rejected["error"])
        verify.assert_called_once()
        self.trial.assert_called_once()

    def test_a_later_comparison_can_use_new_candidates_without_repeating_prior_arms(self):
        parent = self.parent(exploration_concurrency=1)
        packet = self.start(parent)
        first = parent.submit(packet["id"], plan(packet["view"]))
        packet = first["pending"]
        packet = parent.submit(
            packet["id"], dict(next="discover", reason="Check two more alternatives")
        )["pending"]
        proposals = demo.policy("discover", packet["view"])["proposals"]
        for item, name in zip(proposals, ("explore", "repeat_test")):
            item["id"] = name
        packet = parent.submit(packet["id"], dict(proposals=proposals))["pending"]
        second = plan(packet["view"])
        for choice, proposal in zip(second["explore"], proposals):
            choice["next"] = proposal["id"]
        result = parent.submit(packet["id"], second)
        self.assertEqual(len(result["explored"]), 4)
        self.assertEqual(len(result["branch_facts"]), 4)
        self.assertEqual(self.trial.call_count, 4)
        self.assertEqual(result["explored"]["full"], first["explored"]["full"])
        self.assertEqual(result["explored"]["explore"]["status"], "completed")
        self.confirm.assert_not_called()

    def test_withdrawing_a_source_retires_dependent_scores_and_outcomes(self):
        def screen(stage, view):
            reply = demo.screen(stage, view)
            if stage == "plan":
                reply["refs"][0] = "facts." + view["proposal"]["observation"]
            return reply

        def challenge(stage, view):
            return dict(level=4, concern="Recheck the original score", refs=["measurement.value"])

        parent = self.parent(screen=screen, audit=challenge)
        packet = self.start(parent)
        first = demo.policy("prioritize", packet["view"], model="full")
        choice = parent.submit(packet["id"], first)["pending"]
        pending = parent.submit(choice["id"], dict(next="discover", reason="Test variants"))[
            "pending"
        ]
        ideas = demo.policy("discover", pending["view"])["proposals"]
        request = plan(dict(completed={}))
        for item, arm in zip(ideas, request["explore"]):
            item.update(id=item["id"] + "_variant", observation="result_full")
            arm["next"] = item["id"]
        priority = parent.submit(pending["id"], dict(proposals=ideas))["pending"]
        joined = parent.submit(priority["id"], request)["pending"]
        self.assertEqual(len(joined["view"]["exploration"]["outcomes"]), 2)
        nomination = dict(next="finish", nomination="full", reason="Only parent test")
        objection = parent.submit(joined["id"], nomination)["pending"]
        defer = dict(route="defer", impact="Withhold score", test="Collect more data")
        after = parent.submit(objection["id"], defer)
        self.assertFalse(after["branch_facts"])
        self.assertFalse(after["pending"]["view"]["exploration"]["outcomes"])
        row = Journal(self.db).entries("root")[joined["step"]]
        self.assertEqual(len(row["data"]["exploration_outcomes"]), 2)

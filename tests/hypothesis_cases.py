"""Integration tests for the hypothesis pool, selection and retrieval provenance."""
from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.checkpoints import solution
from leanresearch.discovery import Search, Hit, VERSION
from leanresearch.journal import Journal
from leanresearch.reviewed import run_reviewed
from tests.reviewed_cases import OBJECTIVE, approve, audit, comparison, measure, policy
from tests.search_cases import CITATION, QUESTION
from tests.workflow_contracts import altered


def idea(name, **more):
    return dict(
        id=name,
        observation="trace",
        mechanism=f"Mechanism {name}",
        prediction=f"Smaller errors in group {name}",
        **more,
    )


def choose(name, **more):
    return dict(
        dict(next=name, reason="Control for delay", falsifier="No gain on delayed pairs"), **more
    )


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class HypothesisTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.trial = Mock(return_value={"error": 2})
        self.tools = {"experiment": self.trial, "measure": measure}
        self.confirm = Mock(return_value={"accept": True})

    def run_study(self, decide, name="study", screen=approve, audit=audit, **opts):
        return run_reviewed(
            self.db,
            name,
            objective=OBJECTIVE,
            policy=decide,
            screen=screen,
            audit=audit,
            audit_rate=0,
            tools=self.tools,
            confirm=self.confirm,
            **opts,
        )

    def test_correct_original_observation_at_the_same_step_after_a_new_result(self):
        def decide(phase, view):
            if phase == "discover":
                return {"hypotheses": [idea("other"), idea("original")]}
            if phase == "prioritize":
                if not view["completed"]:
                    return choose("other", shortlist=["other", "original"])
                if "original" not in view["completed"]:
                    return choose("original")
            return policy(phase, view)

        def wrong_fact(stage, view):
            if stage == "hypothesis" and view["proposal"]["id"] == "original":
                return dict(
                    level=1,
                    claim="Lower paired error",
                    concern="The other result may be a confounder",
                    check="The comparison is meaningful on paired readings.",
                    refs=["facts.result_other", "formalization.claim"],
                )
            return approve(stage, view)

        failed = self.run_study(decide, "unattended", screen=wrong_fact)
        self.assertEqual(failed["status"], "failed")
        self.assertIn("facts.trace", failed["reason"])
        self.trial.reset_mock()
        paused = self.run_study(decide, screen=wrong_fact, interactive=True)
        self.assertEqual(paused["status"], "paused")
        pending = paused["pending_review"]
        self.assertEqual(pending["phase"], "screen")
        self.assertEqual(pending["step"], paused["callbacks"] + 1)
        self.assertEqual(pending["required_refs"], [["facts.trace"], ["formalization.claim"]])
        self.assertIn("facts.trace", pending["attempts"][0]["error"])
        self.assertIn("result_other", pending["view"]["facts"])
        self.assertEqual(len(Journal(self.db).entries("study")), pending["step"])
        self.trial.assert_called_once()
        self.confirm.assert_not_called()

        def correct(stage, view):
            if view["callbacks"] + 1 == pending["step"]:
                self.assertEqual(view, pending["view"])
                return dict(wrong_fact(stage, view), refs=["facts.trace", "formalization.claim"])
            return approve(stage, view)

        result = self.run_study(decide, screen=correct, interactive=True, resume=True)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertNotIn("pending_review", result)
        self.assertEqual(self.trial.call_count, 2)
        self.confirm.assert_called_once()
        data = Journal(self.db).entries("study")[pending["step"]]["data"]
        self.assertEqual(data["invalid_attempts"], pending["attempts"])
        self.assertEqual(data["invalid_attempts"][0]["result"]["refs"][0], "facts.result_other")
        self.assertEqual(data["result"]["refs"][0], "facts.trace")
        self.assertEqual(result["dossiers"]["original"]["comments"][0]["id"], pending["step"])

    def test_choice_can_include_the_claim_but_cannot_skip_verification(self):
        def decide(phase, view):
            if phase == "discover":
                return {"hypotheses": [idea("a")]}
            if phase == "prioritize" and not view["rejected"]:
                return choose(
                    "a",
                    shortlist=["a"],
                    formalization=dict(
                        domain="Unit interval", claim="Doubling is bounded by one", verification={}
                    ),
                )
            self.assertNotEqual(phase, "formalize")
            return policy(phase, view)

        self.tools["verification"] = Mock(
            return_value=dict(
                status="refuted",
                mode="prove",
                checked=dict(domain="Unit interval", claim="Doubling is bounded by one"),
            )
        )
        result = self.run_study(decide)
        self.assertEqual(result["status"], "retained", result["reason"])
        self.tools["verification"].assert_called_once()
        self.assertIn("a", result["rejected"])
        self.trial.assert_not_called()
        self.confirm.assert_not_called()

    def test_pool_reranks_only_when_requested_and_promotes_one_at_a_time(self):
        views = []

        def decide(phase, view):
            if phase == "discover":
                return {
                    "hypotheses": [idea(str(i)) for i in range(50)]
                    + [idea("rival", related={"0": "alternative"}), dict(idea("0"), id="copy")]
                }
            if phase == "prioritize":
                views.append(view)
                if len(views) == 1:
                    return choose("0", shortlist=["0", "1", "2"], park={"rival": "No data yet"})
                if len(views) == 2:
                    return choose("1")
                if len(views) == 3:
                    return choose("rival", shortlist=["rival", "2"], reason="Mismatch in group 1")
                return dict(next="finish", nomination="0", reason="Best screened improvement")
            return policy(phase, view)

        def cite_rival(stage, view):
            reply = audit(stage, view)
            if stage == "selection":
                reply["refs"].append(f"alternatives.{reply['rival']}.proposal.mechanism")
            return reply

        result = self.run_study(decide, audit=cite_rival)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(len(result["hypotheses"]), 52)
        self.assertEqual(result["hypotheses"]["copy"]["duplicate_of"], "0")
        self.assertEqual(views[0]["dossiers"], {})
        self.assertEqual(views[1]["shortlist"], ["1", "2"])
        self.assertNotIn("result_0", views[1]["facts"])
        self.assertEqual(views[1]["completed"]["0"], result["facts"]["result_0"])
        self.assertEqual(views[1]["hypotheses"]["0"]["status"], "promoted")
        self.assertNotIn("mechanism", views[1]["hypotheses"]["0"])
        self.assertEqual(views[1]["dossiers"]["0"]["proposal"]["idea"], "Mechanism 0")
        self.assertEqual(result["hypotheses"]["0"]["mechanism"], "Mechanism 0")
        self.assertEqual(views[1]["hypotheses"]["rival"]["status"], "parked")
        self.assertEqual(views[2]["shortlist"], ["2"])
        self.assertTrue(any(c["proposal"] == "1" for c in views[2]["changes"]))
        self.assertEqual(set(result["dossiers"]), {"0", "1", "rival"})
        self.assertEqual(result["dossiers"]["rival"]["proposal"]["related"], {"0": "alternative"})
        self.assertEqual(result["shortlist"], ["2"])
        self.assertEqual(self.trial.call_count, 3)
        self.confirm.assert_called_once()

    def test_multiple_opportunity_explanations_and_single_promotion_after_restart(self):
        def decide(phase, view):
            if phase == "reconnaissance":
                return dict(
                    policy(phase, view),
                    opportunities=[
                        dict(
                            id="o",
                            observation="trace",
                            contrast="Opposite signs",
                            test="Group errors",
                        )
                    ],
                )
            if phase == "discover":
                return {"hypotheses": [idea("a", opportunity="o"), idea("b", opportunity="o")]}
            if phase == "prioritize" and not view["completed"]:
                return choose("a", shortlist=["a", "b"])
            return policy(phase, view)

        save = Journal.record

        def crash(journal, run, kind, *args):
            save(journal, run, kind, *args)
            if kind == "prioritize":
                raise RuntimeError("interruption")

        with patch.object(Journal, "record", crash), self.assertRaises(RuntimeError):
            self.run_study(decide)
        result = self.run_study(decide, resume=True)
        self.assertEqual(result["opportunities"]["o"]["hypotheses"], ["a", "b"])
        self.assertEqual(result["hypotheses"]["b"]["status"], "available")
        self.assertEqual(list(result["dossiers"]), ["a"])
        self.trial.assert_called_once()

    def test_duplicate_alone_cannot_close_an_opportunity(self):
        def decide(phase, view):
            if phase == "discover":
                return dict(
                    hypotheses=[idea("a"), dict(idea("a"), id="b", opportunity="o")],
                    opportunities=[
                        dict(id="o", observation="trace", contrast="Gap", test="Check timing")
                    ],
                )
            if phase == "prioritize":
                return dict(
                    next="finish",
                    reason="No evidence",
                    comparison=dict(opportunity="o", reason="Need new traces"),
                )
            return policy(phase, view)

        result = self.run_study(decide)
        self.assertEqual(result["status"], "retained", result["reason"])
        self.assertEqual(result["opportunities"]["o"]["status"], "open")
        self.assertEqual(result["hypotheses"]["b"]["duplicate_of"], "a")

    def test_repair_withdraws_only_hypotheses_based_on_the_reopened_score(self):
        def review(stage, view):
            if stage == "evidence" and view["proposal"]["id"] == "a" and "feedback" not in view:
                return dict(comparison(stage, view), level=2, claim="Stable", concern="Timing")
            return approve(stage, view)

        def block(stage, view):
            if stage == "selection":
                return dict(level=5, refs=["measurement.value"], concern="Wrong denominator")
            return approve(stage, view)

        def decide(phase, view):
            if phase == "discover":
                if "result_a" in view["facts"]:
                    return dict(hypotheses=[dict(idea("child"), observation="result_a")])
                return dict(hypotheses=[idea("a"), idea("b"), idea("independent")])
            if phase == "prioritize":
                if "a" not in view["completed"]:
                    return choose("a", shortlist=["a"])
                if "child" not in view["hypotheses"]:
                    return dict(next="discover", reason="Inspect result a")
                if "b" not in view["completed"]:
                    return choose("b", shortlist=["b", "child", "independent"])
                if view["hypotheses"]["child"]["status"] == "withdrawn":
                    return dict(next="finish", reason="Revised score lacks support")
                return dict(next="finish", nomination="a", reason="Strongest candidate")
            if phase == "argue":
                return dict(policy(phase, view), route="measure")
            return policy(phase, view)

        result = self.run_study(decide, screen=review, audit=block)
        self.assertEqual(result["status"], "retained", result["reason"])
        self.assertIn("result_a", result["facts"])
        self.assertEqual(result["hypotheses"]["child"]["status"], "withdrawn")
        self.assertEqual(result["shortlist"], ["independent"])
        self.assertEqual(self.trial.call_count, 2)

    def test_batch_search_and_refinement_keep_exact_sources_on_hypothesis(self):
        def lookup(query):
            if query == "miss":
                raise ValueError("unavailable")
            hit = Hit(1, "A", "theorem", "∀ x, x = x", "https://example.test/a")
            return Search(query, VERSION, 5, "2026-01-01T00:00:00Z", (hit,))

        self.tools["search"] = Mock(side_effect=lookup)

        def decide(phase, view):
            if phase == "discover":
                if not view["searches"]:
                    request = dict(QUESTION, hypothesis="a")
                    return dict(
                        hypotheses=[idea("a")],
                        search=[request, dict(request, query="miss"), request],
                    )
                self.assertEqual(len(view["searches"]), 2)
                self.assertIn("unavailable", view["searches"][1]["error"])
                return {"hypotheses": [], "citations": [dict(CITATION, hypothesis="a")]}
            if phase == "prioritize" and not view["completed"]:
                return choose("a", shortlist=["a"])
            return policy(phase, view)

        result = self.run_study(decide)
        self.assertEqual(result["status"], "recommended", result["reason"])
        self.assertEqual(result["hypotheses"]["a"]["citations"][0]["step"], 3)
        self.assertEqual(
            result["solution"]["representation"]["citations"],
            [{key: CITATION[key] for key in ("step", "rank", "assumptions")}],
        )
        self.assertEqual(result["leads"][0]["hit"]["formal_name"], "A")
        self.assertEqual(result["leads"][0]["source_query"], QUESTION["query"])
        self.assertEqual(self.tools["search"].call_count, 2)
        entries = Journal(self.db).entries("study")
        search = entries[CITATION["step"]]
        reply = next(
            e for e in entries if e["kind"] == "discover" and "citations" in e["data"]["result"]
        )
        for row, path, value in (
            (search, "$.result.hits[0].type", "A different theorem"),
            (search, "$.result.hits[0].rank", True),
            (search, "$.inputs.observation", "other"),
            (reply, "$.result.citations[0].assumptions", "A different premise"),
        ):
            with self.subTest(path=path), altered(self.db, row, path, value):
                with self.assertRaisesRegex(ValueError, "citation"):
                    solution(self.db, "study")
        self.assertEqual(solution(self.db, "study"), result["solution"])

    def test_invalid_links_ranking_and_promotion_fail_before_experiment(self):
        for i, (items, decision) in enumerate(
            [
                ([idea("a", related={"missing": "rival"})], choose("a", shortlist=["a"])),
                ([idea("a"), idea("a")], choose("a", shortlist=["a"])),
                ([idea("a")], choose("a", shortlist=["a", "a"])),
                ([idea("a")], choose("a", shortlist=["missing"])),
                ([idea("a"), idea("b")], choose("b", shortlist=["a", "b"])),
                ([idea("a")], dict(next="a", shortlist=["a"], reason="No falsifier")),
                ([idea("a")], choose("a", shortlist=["a"], park={"a": "No data"})),
                ([idea("a"), dict(idea("a"), id="b")], choose("b", shortlist=["b"])),
                ([idea("a")], choose("a", shortlist=["a"], formalization={"domain": "Trace"})),
            ]
        ):

            def decide(phase, view):
                if phase == "discover":
                    return dict(hypotheses=items)
                if phase == "prioritize":
                    return decision
                return policy(phase, view)

            with self.subTest(case=i):
                result = self.run_study(decide, str(i))
                self.assertEqual(result["status"], "failed")
                self.assertFalse(result["dossiers"])
                self.assertFalse(result["active"])
                self.assertNotIn("promoted", {h["status"] for h in result["hypotheses"].values()})
        self.trial.assert_not_called()
        self.confirm.assert_not_called()

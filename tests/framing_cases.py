"""Prompt intake, human decisions and separation of discovery views."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from leanresearch.discovery import Hit, Search, VERSION
from leanresearch.journal import Journal
from leanresearch.reviewed import Study
from tests.search_cases import CITATION, QUESTION
from tests.test_discovery import HIT


FACTS = {"trace": "The trace includes both positive and negative readings."}
BRIEF = dict(
    objective="Explain the trace",
    constraints="Use observed readings only",
    suggestions=["fit splines"],
    sources=dict(objective="prompt", constraints="facts.trace", suggestions="prompt"),
)
DECISION = dict(
    subject="purpose",
    question="What would you use the result for?",
    observation="trace",
    impact="high",
    resolution_source="user",
    alternatives=[
        dict(interpretation="Explanation", consequence="Compare mechanisms"),
        dict(interpretation="Prediction", consequence="Reserve later observations"),
    ],
)
IDEA = dict(id="blind", observation="trace", mechanism="Reversal", prediction="A sign change")


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class FramingTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "study.db"
        self.search = Mock(side_effect=TimeoutError("unavailable"))
        self.study = self.reopen()
        self.packet = self.study.start()["pending"]

    def reopen(self):
        return Study(
            self.db,
            "trial",
            prompt="Explain the trace. Maybe fit splines?",
            tools={"search": self.search},
        )

    def reply(self, **response):
        result = self.study.submit(self.packet["id"], response)
        self.packet = result.get("pending")
        return result

    def test_deciding_tradeoff_reaches_both_researchers_without_the_private_reason(self):
        self.reply(facts=FACTS, clarify=DECISION)
        self.reply(answer="For my class, favor explanation over forecast accuracy. Try splines.")
        self.assertIn("brief.objective", self.packet["view"]["instructions"])
        question = "Explain sign changes even at the expense of forecast accuracy."
        self.reply(
            brief=dict(
                BRIEF,
                objective=question,
                purpose="A classroom demonstration",
                sources=dict(BRIEF["sources"], objective="answer.2", purpose="answer.2"),
            )
        )
        self.reply(
            outcome=dict(criterion="favor explanation", rules_out="A forecast alone"),
            skip_search="Compare measured changes first.",
        )
        for phase in ("independent", "discover"):
            packet = self.reopen().pending()
            self.assertEqual(packet["phase"], phase)
            self.assertEqual(packet["view"]["objective"]["question"], question)
            for private in ("class", "splines", "A forecast alone"):
                self.assertNotIn(private, str(packet))
            self.reply(hypotheses=[IDEA] if phase == "independent" else [])
        self.assertEqual(self.packet["view"]["brief"]["purpose"], "A classroom demonstration")

    def test_human_interrupt_and_blind_discovery_survive_restart(self):
        self.reply(facts=FACTS, clarify=DECISION)
        self.assertEqual(self.packet["role"], "user")
        self.assertIn(FACTS["trace"], str(self.packet["view"]))
        self.assertNotIn("splines", str(self.packet))
        self.study = self.reopen()
        self.assertEqual(self.packet, self.study.pending())
        self.reply(answer=" ")
        self.assertEqual(self.packet["role"], "user")
        self.reply(answer="An explanatory demonstration for a class")
        answer = self.packet["view"]["answers"][0]
        self.assertEqual(answer["step"], 2)
        self.assertIn("class", answer["answer"])
        self.assertEqual(answer["alternatives"], DECISION["alternatives"])
        brief = dict(BRIEF, purpose="Teaching", sources=dict(BRIEF["sources"], purpose="answer.2"))
        self.reply(brief=brief)
        self.assertEqual(self.packet["phase"], "structure")
        self.reply(
            search=QUESTION,
            outcome=dict(
                criterion="An explanatory demonstration for a class", rules_out="A forecast alone"
            ),
        )
        self.assertEqual(self.packet["role"], "independent")
        self.assertEqual(set(self.packet["view"]), {"objective", "facts"})
        for private in ("splines", "class", "Teaching", "unavailable", QUESTION["query"]):
            self.assertNotIn(private, str(self.packet))
        self.reply(hypotheses=[IDEA])
        self.assertEqual(self.packet["phase"], "discover")
        self.assertIn("unavailable", str(self.packet["view"]["searches"]))
        self.assertNotIn("Reversal", str(self.packet["view"]))
        self.reply(hypotheses=[])
        self.assertIn("search_impact", self.packet["error"])
        self.reply(hypotheses=[], search_impact="Lookup failed. No mathematical support.")
        self.assertEqual(self.packet["view"]["brief"], brief)
        self.assertIn("blind", self.packet["view"]["hypotheses"])
        for bad in (
            dict(next="blind"),
            dict(next="finish", shortlist=[]),
            dict(next="finish", shortlist=["missing"]),
            dict(next="finish", shortlist=["blind"], nomination="blind"),
        ):
            self.reply(**bad, reason="Review the reversal")
            self.assertEqual(self.packet["phase"], "prioritize")
        result = self.reply(next="finish", shortlist=["blind"], reason="Test sign changes first")
        self.assertEqual(result["status"], "retained")
        self.assertEqual(result["shortlist"], ["blind"])
        self.assertIsNone(result["solution"])
        self.assertFalse(result["dossiers"])
        self.search.assert_called_once()

    def test_early_search_and_deliberate_skip_need_no_forced_question(self):
        self.reply(facts=FACTS, search=QUESTION)
        self.assertEqual(self.packet["phase"], "reconnaissance")
        self.assertEqual(len(self.packet["view"]["searches"]), 1)
        self.reply(brief=BRIEF)
        self.reply(
            skip_search="The available search service failed earlier.",
            outcome={"criterion": "Explain the trace", "rules_out": "Forecast only"},
        )
        self.reply(hypotheses=[])
        self.assertIn("error", self.packet)
        self.reply(hypotheses=[dict(IDEA, id="seed", mechanism="Amplification")])
        self.reply(search=dict(QUESTION, query="Signs of products in a linear ordered ring"))
        self.reply(hypotheses=[IDEA], search_impact="Both failed. Rely on observed signs only.")
        self.assertEqual(self.packet["phase"], "prioritize")
        self.assertEqual(self.search.call_count, 2)

    def test_distinct_end_results_pause_before_search_despite_a_stated_purpose(self):
        brief = dict(
            BRIEF, purpose="Benchmark the method", sources=dict(BRIEF["sources"], purpose="prompt")
        )
        self.reply(facts=FACTS, brief=brief)
        self.assertIn("outcome_check", self.packet["view"])
        self.assertNotIn("Benchmark the method", str(self.packet["view"]))
        self.reply(search=QUESTION)
        self.assertIn("outcome", self.packet["error"])
        self.reply(search=QUESTION, outcome={"criterion": "A reliable forecast"})
        self.assertIn("error", self.packet)
        self.reply(
            search=QUESTION,
            outcome=dict(observation="trace", alternatives=DECISION["alternatives"]),
        )
        self.assertEqual(self.packet["role"], "user")
        self.assertEqual(self.packet["view"]["alternatives"], DECISION["alternatives"])
        self.search.assert_not_called()
        self.study = self.reopen()
        step = self.packet["step"]
        self.assertEqual(self.study.pending(), self.packet)
        self.reply(answer="Explain, even if a forecast would be more accurate.")
        self.reply(
            brief=dict(
                brief,
                purpose="Explanation",
                sources=dict(brief["sources"], purpose=f"answer.{step}"),
            )
        )
        self.assertIn("outcome_check", self.packet["view"])
        self.reply(
            search=QUESTION,
            outcome=dict(
                criterion="Explain, even if a forecast would be more accurate.",
                rules_out="Favoring a lower forecast error",
            ),
        )
        self.assertEqual(self.packet["phase"], "independent")
        self.search.assert_called_once()

    def test_nonresponsive_answer_cannot_settle_a_purpose_question(self):
        self.reply(facts=FACTS, clarify=DECISION)
        self.reply(answer="Please send a PDF.")
        self.reply(
            brief=dict(
                BRIEF, deliverables=["PDF"], sources=dict(BRIEF["sources"], deliverables="answer.2")
            )
        )
        self.reply(skip_search="Check the inputs first")
        self.assertEqual(self.packet["phase"], "structure")
        self.assertIn("outcome_check", self.packet["view"])
        self.assertIn("error", self.packet)
        self.reply(outcome=dict(observation="trace", alternatives=DECISION["alternatives"]))
        self.assertEqual(self.packet["role"], "user")

    def test_a_format_reply_does_not_decide_the_outcome(self):
        self.reply(
            facts=FACTS,
            clarify=dict(
                DECISION,
                subject="format",
                question="PDF or web?",
                alternatives=[
                    dict(interpretation="PDF", consequence="Printable report"),
                    dict(interpretation="Web", consequence="Interactive chart"),
                ],
            ),
        )
        self.reply(answer="PDF. The priority is to identify a sensor fault.")
        self.reply(
            brief=dict(
                BRIEF, deliverables=["PDF"], sources=dict(BRIEF["sources"], deliverables="answer.2")
            )
        )
        self.assertIn("outcome_check", self.packet["view"])
        for bad in (
            dict(criterion="?"),
            dict(criterion="Maybe fit splines?"),
            dict(criterion="?", rules_out="No prediction"),
        ):
            self.reply(skip_search="Review instruments", outcome=bad)
            self.assertIn("error", self.packet)
        self.reply(
            skip_search="Review instruments",
            outcome=dict(
                criterion="The priority is to identify a sensor fault.",
                rules_out="Only fitting a curve",
            ),
        )
        self.assertEqual(self.packet["phase"], "independent")

    def test_speculative_uses_do_not_choose_a_winner(self):
        self.reply(facts=FACTS, brief=BRIEF)
        self.reply(
            skip_search="Check calibration",
            outcome=dict(
                uses=["Diagnose reversal", "Identify a sensor fault"],
                shared_result="A diagnosis distinguishing sensor error from real reversal",
            ),
        )
        self.assertIn("error", self.packet)
        outcome = dict(criterion="Explain the trace", rules_out="Just fit a curve")
        self.reply(skip_search="Check calibration", outcome=outcome)
        self.assertEqual(self.packet["phase"], "independent")
        self.assertNotIn("calibration", str(self.packet))
        self.reply(hypotheses=[IDEA])
        self.assertNotIn("Just fit a curve", str(self.packet))
        self.reply(hypotheses=[])
        self.assertEqual(self.packet["view"]["outcome"], outcome)

    def test_structure_can_challenge_an_assumption_without_leaking_search_evidence(self):
        self.reply(facts=FACTS, search=QUESTION)
        draft = dict(
            facts={"later": "Untrusted search interpretation."},
            brief=dict(
                BRIEF,
                assumptions=["Focus on the average"],
                sources=dict(BRIEF["sources"], assumptions="assumption"),
            ),
        )
        self.reply(**draft)
        self.assertNotIn("Focus on the average", str(self.packet["view"]))
        self.reply(clarify=DECISION)
        self.assertEqual(self.packet["role"], "user")
        step = self.packet["step"]
        self.reply(answer="Demonstrate the range")
        self.reply(brief=BRIEF)
        self.assertIn("error", self.packet)
        self.reply(
            brief=dict(
                BRIEF,
                purpose="Demonstration",
                sources=dict(BRIEF["sources"], purpose=f"answer.{step}"),
            )
        )
        self.assertEqual(self.packet["phase"], "structure")
        self.reply(
            skip_search="Previous lookup exhausted the relevant relation",
            outcome=dict(criterion="Demonstrate the range", rules_out="Show the mean alone"),
        )
        self.assertEqual(self.packet["role"], "independent")
        self.assertEqual(self.packet["view"]["facts"], FACTS)
        self.reply(hypotheses=[dict(IDEA, observation="later")])
        self.assertIn("error", self.packet)
        self.reply(hypotheses=[IDEA])
        self.assertEqual(self.packet["phase"], "discover")
        self.search.assert_called_once()

    def test_reopen_only_the_affected_decision(self):
        self.reply(facts=FACTS, brief=BRIEF)
        self.reply(
            skip_search="No relevant mathematical relation",
            outcome={"criterion": "Explain the trace", "rules_out": "Forecast only"},
        )
        self.reply(hypotheses=[IDEA])
        self.reply(hypotheses=[])
        self.reply(next="clarify", reason="Scope requested", clarify=DECISION)
        step = self.packet["step"]
        self.reply(answer="A classroom illustration")
        self.reply(search=QUESTION)
        self.reply(
            brief=dict(
                BRIEF, purpose="Teaching", sources=dict(BRIEF["sources"], purpose=f"answer.{step}")
            )
        )
        self.assertEqual(self.packet["phase"], "discover")
        self.assertIn("blind", self.packet["view"]["hypotheses"])
        self.reply(hypotheses=[], search_impact="The lookup failed.")
        self.assertNotIn("outcome", self.packet["view"])
        self.reply(next="clarify", reason="Resolve a new requirement", clarify=DECISION)
        step = self.packet["step"]
        self.reply(answer="The goal changed to predicting the next reading")
        self.reply(
            brief=dict(
                BRIEF,
                objective="Predict the next reading",
                sources=dict(BRIEF["sources"], objective=f"answer.{step}"),
            )
        )
        self.assertEqual(self.packet["phase"], "structure")
        self.reply(
            skip_search="Already searched",
            outcome=dict(
                criterion="predicting the next reading", rules_out="Only explain the observations"
            ),
        )
        self.assertEqual(self.packet["phase"], "independent")
        result = self.reply(abstain="No defensible forecast from these observations.")
        self.assertFalse(result["hypotheses"])
        self.assertEqual(result["status"], "retained")
        self.assertIsNone(result["solution"])

    def test_opportunities_do_not_disclose_a_blind_match_during_search(self):
        self.reply(facts=FACTS, brief=BRIEF)
        self.reply(
            skip_search="Inspect sign changes first.",
            outcome=dict(criterion="Explain the trace", rules_out="Forecast only"),
        )
        self.reply(hypotheses=[IDEA])
        self.reply(
            opportunities=[
                dict(id=k, observation="trace", contrast=k, test="Compare signs")
                for k in ("alternation", "persistence")
            ],
            hypotheses=[
                dict(IDEA, id="g", opportunity="alternation"),
                dict(IDEA, id="h", mechanism="Inertia", opportunity="persistence"),
            ],
            search=QUESTION,
        )
        draft = self.reopen().pending()["view"]
        self.assertEqual(set(draft["opportunities"]), {"alternation", "persistence"})
        self.reply(hypotheses=[], search_impact="Lookup failed.")
        ranked = self.packet["view"]
        self.assertEqual(self.packet["phase"], "prioritize")
        self.assertEqual(set(ranked["opportunities"]), {"alternation"})
        self.assertEqual(ranked["hypotheses"]["g"]["duplicate_of"], "blind")

    def test_reframing_retires_targeted_searches_without_losing_general_math(self):
        self.search.side_effect = lambda query: Search(
            query, VERSION, 5, "2026-01-01T00:00:00Z", (Hit(rank=1, **HIT),)
        )
        self.reply(facts=FACTS, brief=BRIEF)
        self.reply(
            search=QUESTION,
            outcome=dict(criterion="Explain the trace", rules_out="Forecast only"),
        )
        self.reply(hypotheses=[IDEA])
        guided = dict(IDEA, id="g", mechanism="Alternating gain")
        query = dict(QUESTION, hypothesis="g", query="Bound an absolute error")
        self.reply(hypotheses=[guided], search=query)
        general, targeted = self.packet["view"]["searches"]
        cite = dict(CITATION, hypothesis="g", step=targeted["step"])
        self.reply(hypotheses=[], citations=[cite], search_impact="Only the bound helped.")
        self.reply(next="clarify", reason="Resolve the goal", clarify=DECISION)
        source = f"answer.{self.packet['step']}"
        self.reply(answer="Forecast the next observation.")
        self.reply(
            brief=dict(
                BRIEF,
                objective="Forecast the next observation",
                sources=dict(BRIEF["sources"], objective=source),
            )
        )
        self.reply(
            skip_search="No new mathematical question",
            outcome=dict(criterion="Forecast the next observation", rules_out="Explain only"),
        )
        self.reply(hypotheses=[IDEA])
        view = self.reopen().pending()["view"]
        self.assertEqual(view["searches"], [general])
        self.assertNotIn("search_impact", view["lean_finder"])
        forecast = dict(guided, mechanism="Trend", prediction="Next value increases")
        self.reply(hypotheses=[forecast], citations=[cite])
        self.assertIn("error", self.packet)
        self.reply(hypotheses=[forecast])
        self.assertEqual(self.packet["phase"], "prioritize")
        self.assertNotIn("search_impact", self.packet["view"])
        self.assertFalse(self.packet["view"]["hypotheses"]["g"]["citations"])
        entry = Journal(self.db).entries("trial")[targeted["step"]]
        self.assertEqual(entry["data"]["inputs"], query)

    def test_reject_speculation_and_unsupported_sources(self):
        for bad in (
            dict(DECISION, impact="low"),
            dict(DECISION, resolution_source="data"),
            dict(DECISION, observation="missing"),
            dict(DECISION, alternatives=DECISION["alternatives"] * 0),
        ):
            self.reply(facts=FACTS, clarify=bad)
            self.assertIn("error", self.packet)
        self.reply(
            facts=FACTS, brief=dict(BRIEF, sources=dict(BRIEF["sources"], objective="answer.9"))
        )
        self.assertIn("error", self.packet)
        self.reply(facts=FACTS, brief=BRIEF)
        self.reply(skip_search=" ")
        self.assertEqual(self.packet["phase"], "structure")
        self.reply(
            skip_search="No relevant mathematical distinction.",
            outcome={"criterion": "Explain the trace", "rules_out": "Forecast only"},
        )
        self.assertEqual(self.packet["phase"], "independent")

    def test_mixed_entry_and_shared_actor_rejected(self):
        for kwargs in (
            dict(problem={}),
            dict(objective={}),
            dict(independent=self.search, policy=self.search),
        ):
            with self.assertRaises(ValueError):
                Study(self.db, "bad", prompt="Why?", tools={}, **kwargs)

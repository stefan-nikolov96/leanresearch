"""Prompt intake, human decisions and separation of discovery views."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from leanresearch.reviewed import Study
from tests.search_cases import QUESTION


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
        self.reply(search=QUESTION)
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
        self.reply(skip_search="The available search service failed earlier.")
        self.reply(hypotheses=[])
        self.assertIn("error", self.packet)
        self.reply(hypotheses=[dict(IDEA, id="seed", mechanism="Amplification")])
        self.reply(search=dict(QUESTION, query="Signs of products in a linear ordered ring"))
        self.reply(hypotheses=[IDEA], search_impact="Both failed. Rely on observed signs only.")
        self.assertEqual(self.packet["phase"], "prioritize")
        self.assertEqual(self.search.call_count, 2)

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
        self.assertIn("proceed_because", self.packet["error"])
        self.reply(**draft, proceed_because="Both uses require estimating a typical reading first.")
        self.assertIn("assumptions", self.packet["view"])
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
        self.reply(skip_search="Previous lookup exhausted the relevant relation")
        self.assertEqual(self.packet["role"], "independent")
        self.assertEqual(self.packet["view"]["facts"], FACTS)
        self.reply(hypotheses=[dict(IDEA, observation="later")])
        self.assertIn("error", self.packet)
        self.reply(hypotheses=[IDEA])
        self.assertEqual(self.packet["phase"], "discover")
        self.search.assert_called_once()

    def test_reopen_only_the_affected_decision(self):
        self.reply(facts=FACTS, brief=BRIEF)
        self.reply(skip_search="No relevant mathematical relation")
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
        self.reply(skip_search="Already searched")
        self.assertEqual(self.packet["phase"], "independent")
        result = self.reply(abstain="No defensible forecast from these observations.")
        self.assertFalse(result["hypotheses"])
        self.assertEqual(result["status"], "retained")
        self.assertIsNone(result["solution"])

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
        self.reply(skip_search="No relevant mathematical distinction.")
        self.assertEqual(self.packet["phase"], "independent")

    def test_mixed_entry_and_shared_actor_rejected(self):
        for kwargs in (
            dict(problem={}),
            dict(objective={}),
            dict(independent=self.search, policy=self.search),
        ):
            with self.assertRaises(ValueError):
                Study(self.db, "bad", prompt="Why?", tools={}, **kwargs)

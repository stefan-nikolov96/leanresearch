"""Citations when blind and search-guided discovery converge."""

from importlib.util import find_spec
from pathlib import Path
import tempfile
import unittest

from leanresearch.discovery import Hit, Search, VERSION
from leanresearch.reviewed import Study
from tests.framing_cases import BRIEF, FACTS, IDEA
from tests.search_cases import CITATION, QUESTION
from tests.test_discovery import HIT


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class DuplicateCitationTests(unittest.TestCase):
    def test_initial_guided_citation_follows_an_exact_independent_match(self):
        def search(query):
            return Search(query, VERSION, 5, "2026-01-01T00:00:00Z", (Hit(rank=1, **HIT),))

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        study = Study(
            Path(tmp.name) / "study.db",
            "trial",
            prompt="Explain the trace. Maybe fit splines?",
            tools={"search": search},
            search_online=False,
        )
        packet = study.start()["pending"]

        def reply(**response):
            nonlocal packet
            packet = study.submit(packet["id"], response)["pending"]

        reply(facts=FACTS, brief=BRIEF)
        reply(
            search=QUESTION,
            outcome={"criterion": "Explain the trace", "rules_out": "Forecast only"},
        )
        self.assertNotIn(HIT["formal_name"], str(packet))
        reply(hypotheses=[IDEA])
        self.assertNotIn(IDEA["mechanism"], str(packet))
        guided = dict(IDEA, id="guided")
        citation = dict(CITATION, hypothesis="guided")
        response = dict(citations=[citation], search_impact=CITATION["reason"])
        for name in ("blind", "unknown"):
            reply(
                hypotheses=[guided],
                citations=[dict(citation, hypothesis=name)],
                search_impact=CITATION["reason"],
            )
            self.assertEqual(packet["error"], "Cite an untested hypothesis")
        for key in ("mechanism", "prediction"):
            reply(hypotheses=[dict(guided, **{key: guided[key].upper()})], **response)
            self.assertEqual(packet["error"], "Cite an untested hypothesis")
        reply(hypotheses=[guided], **response)
        self.assertEqual(packet["phase"], "prioritize", packet.get("error"))
        pool = packet["view"]["hypotheses"]
        self.assertEqual(pool["guided"]["duplicate_of"], "blind")
        self.assertEqual(pool["blind"]["citations"], [citation])
        (lead,) = packet["view"]["leads"]
        self.assertEqual(lead["proposal"], "blind")
        self.assertEqual(lead["cited_as"], "guided")
        self.assertEqual(lead["hit"]["formal_name"], HIT["formal_name"])

        reply(next="discover", reason="Look for a rival mechanism.")
        reply(hypotheses=[], **response)
        self.assertIn("untested hypothesis", packet["error"])

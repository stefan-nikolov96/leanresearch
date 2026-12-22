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
    def test_invalid_inline_reply_keeps_no_partial_ideas_or_leads(self):
        def search(query):
            return Search(query, VERSION, 5, "2026-01-01T00:00:00Z", (Hit(rank=1, **HIT),))

        def policy(phase, view):
            if phase == "reconnaissance":
                return dict(facts=FACTS, brief=BRIEF)
            if phase == "structure":
                return dict(
                    search=[QUESTION, dict(QUESTION, query="Another question")],
                    outcome=dict(criterion="Explain the trace", rules_out="Forecast only"),
                )
            # The second lookup lacks an explanation.
            return dict(
                hypotheses=[dict(IDEA, id="guided")],
                citations=[dict(CITATION, hypothesis="guided")],
            )

        with tempfile.TemporaryDirectory() as folder:
            result = Study(
                Path(folder) / "study.db",
                "trial",
                prompt="Explain the trace.",
                tools=dict(search=search),
                policy=policy,
                independent=lambda *_: dict(hypotheses=[IDEA]),
                search_online=False,
            ).start()
        self.assertEqual(result["status"], "failed")
        self.assertIn("search_impact", result["reason"])
        self.assertEqual(list(result["hypotheses"]), ["blind"])
        self.assertFalse(result["hypotheses"]["blind"]["citations"])
        self.assertFalse(result["leads"])

    def test_targeted_search_and_its_premises_follow_the_selected_idea(self):
        hits = (Hit(rank=1, **HIT), Hit(2, "Other", "theorem", "∀ x, x = x", "https://example.org/other"))

        def search(query):
            return Search(query, VERSION, 5, "2026-01-01T00:00:00Z", hits)

        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        settings = dict(
            prompt="Explain the trace.",
            tools=dict(search=search, experiment=self.fail, measure=self.fail),
            search_online=False,
        )
        db = Path(tmp.name) / "study.db"
        study = Study(db, "trial", **settings)
        packet = study.start()["pending"]

        def reply(**response):
            nonlocal packet
            packet = study.submit(packet["id"], response)["pending"]

        reply(
            facts=FACTS,
            brief=BRIEF,
            evaluation=dict(acceptance="Lower error", metric="MAE", baseline="repeat"),
        )
        reply(
            search=QUESTION,
            outcome=dict(criterion="Explain the trace", rules_out="Forecast only"),
        )
        reply(hypotheses=[IDEA])
        for target in ("blind", "unknown"):
            reply(search=dict(QUESTION, hypothesis=target))
            self.assertIn("error", packet)
            reply(hypotheses=[dict(IDEA, id="rival", related={target: "Opposing sign"})])
            self.assertIn("relationships", packet["error"])
        guided = dict(IDEA, id="guided")
        reply(
            hypotheses=[guided],
            search=dict(QUESTION, hypothesis="guided", query="Bound an absolute error"),
        )
        self.assertNotIn("error", packet)
        self.assertNotIn("blind", str(packet["view"]))
        resumed = Study(db, "trial", **settings).pending()
        self.assertEqual(resumed["view"]["hypotheses"], {"guided": guided})
        step = packet["view"]["searches"][-1]["step"]
        rival = dict(IDEA, id="rival", mechanism="Other explanation", related={"guided": "Rival"})
        selected = dict(CITATION, hypothesis="guided", step=step)
        other = dict(CITATION, hypothesis="rival", rank=2, assumptions="Other premise")
        reply(hypotheses=[rival], citations=[selected])
        self.assertIn("search_impact", packet["error"])
        reply(hypotheses=[rival], citations=[selected, other], leads=["External note"])
        self.assertEqual(packet["phase"], "prioritize", packet.get("error"))
        self.assertEqual(len(packet["view"]["leads"]), 3)
        reply(next="blind", shortlist=["blind"], reason="Test reversal", falsifier="No change")
        self.assertEqual(packet, Study(db, "trial", **settings).pending())
        self.assertEqual(packet["phase"], "formalize")
        (lead,) = packet["view"]["leads"]
        self.assertEqual(lead["proposal"], "blind")
        self.assertEqual(lead["cited_as"], "guided")
        self.assertEqual(lead["assumptions"], selected["assumptions"])
        self.assertEqual(lead["hit"]["formal_name"], HIT["formal_name"])
        self.assertNotIn("Other premise", str(packet))
        reply(domain="Trace", claim="Sign reverses", empirical="Check sign")
        reply(level=4, refs=["formalization.claim"], concern="Missing scale assumption")
        reply(route="formalize", impact="Restrict the domain", test="Check scale")
        self.assertEqual(packet["phase"], "formalize")
        self.assertEqual(packet["view"]["leads"], [lead])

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
        # A researcher can search their own wording even when it only matches
        # after case folding. That is insufficient to transfer a citation.
        upper = dict(guided, id="upper", mechanism=guided["mechanism"].upper())
        reply(hypotheses=[upper], search=dict(QUESTION, hypothesis="upper"))
        self.assertNotIn("error", packet)
        self.assertEqual(packet["view"]["searches"][-1]["inputs"]["hypothesis"], "upper")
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

import json
import unittest

from leanresearch.evidence import compare, dossier, review_packet


def entry(key, kind, *sources, result=None, status="ok"):
    return dict(
        id=key,
        kind=kind,
        inputs={"name": key},
        sources=list(sources),
        result=result,
        status=status,
        elapsed_ms=None if status == "running" else 1.0,
    )


class EvidenceTests(unittest.TestCase):
    def test_dossier_includes_support_for_followups_without_expanding_siblings(self):
        lead = entry("lead", "discover")
        idea = entry("idea", "hypothesis", "lead")
        target = entry("target", "experiment", "idea")
        sibling = entry("sibling", "experiment", "idea")
        check = entry("check", "verify", "target")
        other = entry("other", "discover")
        support = entry("support", "verify", "other")
        trial = entry("trial", "experiment", "check", "support")
        failed = dict(entry("failed", "experiment", "trial", status="error"), error="timeout")
        entries = [lead, idea, target, sibling, check, other, support, trial, failed]
        self.assertEqual(dossier(entries), entries)
        self.assertEqual(
            dossier(entries, "target"), [lead, idea, target, check, other, support, trial, failed]
        )
        with self.assertRaises(ValueError):
            dossier(entries, "missing")

    def test_comparison_preserves_requested_order_and_raw_measurements(self):
        entries = [
            entry("lead", "discover"),
            entry("a", "experiment", "lead", result={"loss": [3, 5]}),
            entry("b", "experiment", result=0),
        ]
        self.assertEqual(
            compare(entries, ["b", "a"]),
            [
                dict(id="b", inputs={"name": "b"}, sources=[], result=0),
                dict(id="a", inputs={"name": "a"}, sources=["lead"], result={"loss": [3, 5]}),
            ],
        )

    def test_comparison_needs_distinct_completed_experiments(self):
        entries = [
            entry("a", "experiment"),
            entry("b", "experiment"),
            entry("c", "experiment", status="running"),
            entry("d", "experiment", status="error"),
            entry("e", "verify"),
        ]
        invalid = [[], ["a"], ["a", "b", "a"], "ab"]
        invalid.extend(["a", key] for key in ("c", "d", "e", "x"))
        for ids in invalid:
            with self.subTest(ids=ids), self.assertRaises(ValueError):
                compare(entries, ids)

    def test_review_excludes_verdicts_even_when_cited_and_keeps_underlying_evidence(self):
        lead = entry("lead", "discover")
        prior = entry("review", "challenge", "lead", result="accept")
        check = entry("check", "verify")
        target = entry("model", "experiment", "review", "check", result=4)
        entries = [
            lead,
            prior,
            entry("rival", "experiment", "lead"),
            check,
            target,
            entry("later", "experiment", "model"),
        ]
        packet = review_packet("How accurate?", entries, "model")
        self.assertEqual(
            json.loads(json.dumps(packet)),
            dict(
                question="How accurate?",
                target="model",
                entries=[lead, check, dict(target, sources=["check"])],
            ),
        )
        self.assertEqual(target["sources"], ["review", "check"])

    def test_review_requires_a_successful_target(self):
        entries = [
            entry("pending", "experiment", status="running"),
            entry("failed", "experiment", status="error"),
            entry("prior", "challenge"),
        ]
        for key in ("missing", "pending", "failed", "prior"):
            with self.subTest(key=key), self.assertRaises(ValueError):
                review_packet("Why?", entries, key)

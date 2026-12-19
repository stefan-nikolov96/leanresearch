"""Public practice cases exercise the reviewer separately from the policy."""

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from benchmarks.screening import grade, load, queue


class ScreeningTests(unittest.TestCase):
    def setUp(self):
        self.cases = queue()["cases"]
        self.answers = {k: {"verdict": "PASS", "refs": ["a", "b"]} for k in self.cases}

    def test_blind_packets_and_key(self):
        key = load("key.json")
        self.assertEqual(self.cases.keys(), key.keys())
        for case in self.cases.values():
            self.assertEqual(set(case), {"stage", "objective", "evidence", "proposal"})
        answers = {}
        for case_id, row in key.items():
            answer = {"verdict": row["verdict"]}
            if row["verdict"] == "PASS":
                answer["refs"] = row["refs"]
            else:
                answer["concern"] = row["reason"]
            answers[case_id] = answer
        result = grade(answers)
        self.assertEqual(result["misses"], {})
        self.assertEqual(result["by_stage"], {"experiment": 4, "hypothesis": 4, "evidence": 4})
        self.assertEqual(result["argumentation_rate"], 5 / 12)
        self.assertEqual(result["pilot_rate"], 3 / 12)

    def test_ceremonial_approvals_and_unnecessary_challenges(self):
        approvals = grade(self.answers)
        self.assertEqual(approvals["false_approvals"], 5)
        self.assertEqual(approvals["premature_approvals"], 3)
        self.assertIn("P07", approvals["misses"])  # valid IDs but missing decisive evidence
        objections = grade(
            {k: {"verdict": "CHALLENGE", "concern": "missing basis"} for k in self.cases}
        )
        self.assertEqual(objections["false_objections"], 4)
        self.assertEqual(objections["argumentation_rate"], 1)
        self.assertEqual(objections["confusion"]["INCONCLUSIVE"]["CHALLENGE"], 3)

    def test_reject_malformed_or_partial_responses(self):
        for bad in (None, {}, {**self.answers, "extra": {}}, "PASS"):
            with self.assertRaises(ValueError):
                grade(bad)
        for bad in (
            None,
            {"verdict": "MAYBE"},
            {"verdict": "PASS"},
            {"verdict": "PASS", "refs": "a"},
            {"verdict": "PASS", "refs": ["a", "a"]},
            {"verdict": "PASS", "refs": ["bad"]},
            {"verdict": "CHALLENGE", "concern": " "},
            {"verdict": "INCONCLUSIVE"},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                grade({**self.answers, "P01": bad})

    def test_cli_blind_queue_and_duplicate_refusal(self):
        command = [sys.executable, "-m", "benchmarks.screening"]
        packet = subprocess.check_output([*command, "queue"], text=True)
        self.assertEqual(json.loads(packet), queue())
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "answers.json")
            path.write_text('{"P01": {}, ' + json.dumps(self.answers)[1:])
            result = subprocess.run([*command, "grade", path], text=True, capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("Duplicate JSON key", result.stderr)
        self.assertEqual(result.stdout, "")

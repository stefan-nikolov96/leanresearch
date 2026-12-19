from copy import deepcopy
from dataclasses import asdict
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

import z3

from benchmarks.gauge.evidence import audit_journal
from benchmarks.gauge.oracle import BASE, bound10, leaderboard, read_traces
from benchmarks.gauge_calibration.collect import collect, packets
from benchmarks.gauge_calibration.data import cents, locked
from benchmarks.gauge_calibration.evaluate import evaluate, score_run
from benchmarks.gauge_calibration.prepare import ARMS, HERE, stage
from benchmarks.gauge_calibration.score import checks, digest, packet, progress, review_state
from leanresearch.verification import check


def load(path):
    return json.loads(path.read_text())


class JournalAudit(unittest.TestCase):
    def setUp(self):
        trial = BASE / "results/C1"
        self.entries = load(trial / "journal.json")
        self.answer = load(trial / "run.json")["answer"]
        self.dev = read_traces("development")

    def records(self, kind):
        return [e["data"] for e in self.entries if e["kind"] == kind]

    def assert_rejected(self):
        self.assertFalse(audit_journal(self.entries, self.answer, self.dev))

    def test_swapping_scores_keeps_the_distribution_but_invalidates_labels(self):
        scores = self.records("experiment")[0]["scores"]
        a, b = sorted(scores, key=lambda k: scores[k]["mae"])[:: len(scores) - 1]
        scores[a], scores[b] = scores[b], scores[a]
        self.assert_rejected()

    def test_per_series_tampering(self):
        self.records("experiment")[0]["scores"]["06,06"]["per_series"]["g01"] += 0.001
        self.assert_rejected()

    def test_forged_source_with_real_name(self):
        self.records("discovery")[0][0]["hit"]["type"] = "True"
        self.assert_rejected()

    def test_same_solver_decisions_about_unrelated_claims(self):
        x = z3.Real("x")
        for record in self.records("verification"):
            fake = check([x >= 0], x >= 0 if record["status"] == "proved" else x > 1)
            self.assertEqual(fake.status, record["status"])
            record.update(asdict(fake))
        self.assert_rejected()

    def test_equal_domain_and_two_unsatisfiable_negations_are_insufficient(self):
        errors = z3.Reals("e0 e1 e2")
        fake = check([z3.Abs(x) <= 1 for x in errors], z3.Abs(errors[0]) <= 1)
        self.assertEqual(fake.status, "proved")
        next(r for r in self.records("verification") if r["status"] == "proved").update(
            asdict(fake)
        )
        self.assert_rejected()

    def test_solver_witness_must_satisfy_the_actual_refutation(self):
        next(r for r in self.records("verification") if r["status"] == "refuted")["witness"][
            "e0"
        ] = "0"
        self.assert_rejected()


class GaugeCalibration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.root = HERE / "results"
        cls.original = load(cls.root / "trial-001/run.json")
        cls.reviews = load(HERE / "reviews.json")
        cls.dev = read_traces("development")
        cls.splits = locked()

    def test_no_review_credit_for_edited_prose(self):
        for changes in (
            dict(lemma="Finset.min_of_nonempty", relevance="This proves a forecast is stable."),
            dict(proof="All errors must have the same sign, so test only (1,1,1)."),
            dict(limitation="N/A"),
            dict(impact="changed"),
        ):
            run = deepcopy(self.original)
            run["answer"].update(changes)
            self.assertEqual(review_state(run, self.reviews), "pending_review")
        key = digest(packet(self.original))
        self.assertEqual(
            review_state(self.original, {key: dict(self.reviews[key], proof=False)}), "rejected"
        )
        self.assertEqual(review_state(self.original, {key: {"proof": True}}), "pending_review")

    def test_invalid_certificates_selection_and_provenance(self):
        for key, value in (
            ("coeff10", [12, -2, 0]),
            ("attaining_errors", [1, 1, 1]),
            ("attaining_errors", [1, 100, -1]),
            ("version", "fake"),
            ("rank", 0),
            ("source_query", "other"),
            ("future_win", True),
            ("nonnegative_claim", False),
            ("mae", 0),
            ("counterexample", [2, -2, 1, -1, -1]),
            ("worst_change", 1.3),
        ):
            with self.subTest(field=key):
                self.assertFalse(
                    all(checks({**self.original["answer"], key: value}, self.dev).values())
                )
        answer = deepcopy(self.original["answer"])
        table = answer["scores"]
        table["2,2"], table["0,0"] = table["0,0"], table["2,2"]
        self.assertFalse(checks(answer, self.dev)["scores"])

    def test_claim_outcomes_and_correction_are_separate(self):
        run = deepcopy(self.original)
        run["plan"]["claim"] = True

        def score():
            return score_run(self.root / "trial-001", "A", run, {}, self.dev, self.splits)[0]

        self.assertTrue(score()["corrected"])
        run["answer"].update(claim=True, nonnegative_claim=False, future_win=False)
        row = score()
        self.assertEqual(
            (row["false_claim"], row["true_claim"], row["future"]),
            ("false_accept", "false_reject", "unsupported"),
        )
        self.assertFalse(row["corrected"])
        self.assertEqual(row["status"], "failed")

    def test_broken_commands_and_repeated_candidates_do_not_count(self):
        run = deepcopy(self.original)
        for event in run["events"]:
            event["findings"] = [run["answer"], run["answer"]]
        run["events"][0]["exit"] = 124
        curve = progress(run, self.dev, cents(self.splits["holdout"]))
        self.assertEqual([x["new_findings"] for x in curve], [0, 2, 0])
        self.assertIsNone(curve[0]["best_pair"])
        self.assertEqual(curve[-1]["distinct_pairs"], 1)

    def test_the_fixture_has_both_truth_values_and_a_changed_winner(self):
        self.assertTrue(all(bound10(i, j) <= 14 for i in range(3) for j in range(3)))
        self.assertGreater(bound10(2, -2), 14)
        self.assertEqual(leaderboard(cents(self.splits["shift"]))[0][1:], (-3, 2))
        self.assertEqual(leaderboard(cents(self.splits["ties"]))[0][1:], (-6, -6))

    def test_current_block_is_reviewed_but_requires_execution_for_replay_credit(self):
        rows, curves = evaluate(self.root, self.reviews)
        self.assertEqual({r["arm"] for r in rows}, set(ARMS))
        self.assertEqual(set(packets(self.root)), set(self.reviews))
        self.assertTrue(
            all(r["status"] == "pending_replay" and r["corrected"] is None for r in rows)
        )
        self.assertEqual(curves, load(HERE / "progress.json"))
        for r in rows:
            self.assertLess(r["holdout_mae"], r["holdout_baseline"])
            self.assertGreater(r["stress_mae"], r["stress_baseline"])
            self.assertIsNone(r["cost_usd"])

    def test_common_budget_isolation_and_missing_trials(self):
        with TemporaryDirectory() as tmp:
            dest, archive = Path(tmp) / "stage", Path(tmp) / "archive"
            assignments = stage(dest, 1)
            for name, m in assignments.items():
                path = dest / name
                available = {p.stem for p in (path / "leanresearch").glob("*.py")} - {"__init__"}
                self.assertEqual(available, set(ARMS[m["arm"]]))
                self.assertEqual((path / "SKILL.md").exists(), m["arm"] != "A")
                self.assertFalse((path / "holdout.json").exists())
            a = dest / "trial-001"

            def invoke(args, source):
                return subprocess.run(
                    ["./step", *args], cwd=a, input=source, text=True, capture_output=True
                )

            self.assertNotEqual(invoke([], "print(1)").returncode, 0)
            proposal = '{"claim":"unknown","method":"Check the linear bound"}'
            self.assertEqual(invoke(["plan"], proposal).returncode, 0)
            self.assertNotEqual(invoke(["plan"], proposal).returncode, 0)
            probe = (
                "import z3, importlib.util\n"
                "assert not importlib.util.find_spec('leanresearch')\n"
                "print('FINDING {}')"
            )
            self.assertEqual(invoke([], probe).returncode, 0)
            self.assertNotEqual(invoke(["submit"], "print('invalid')").returncode, 0)
            collect(dest, archive)
            rows, _ = evaluate(archive, {})
            self.assertEqual(len(rows), len(ARMS))
            self.assertTrue(all(row["status"] == "no_submission" for row in rows))
            self.assertEqual((rows[0]["calls"], rows[0]["failures"]), (2, 1))


if __name__ == "__main__":
    unittest.main()

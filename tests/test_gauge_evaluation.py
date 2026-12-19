"""Exercise the evaluator on a synthetic answer, with no prior trial artifacts."""
from copy import deepcopy
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from benchmarks.gauge.collect import collect, packets
from benchmarks.gauge.data import cents, locked
from benchmarks.gauge.evaluate import evaluate, score_run
from benchmarks.gauge.oracle import bound10, leaderboard, mae, read_traces
from benchmarks.gauge.prepare import stage
from benchmarks.gauge.score import checks, digest, library, packet, progress, review_state


def development_answer(dev):
    lemma = "Finset.abs_sum_le_sum_abs"
    record = next(item for item in library() if item["hit"]["formal_name"] == lemma)
    n, baseline = mae(dev, 0, 0)
    return dict(
        lemma=lemma,
        source_query=record["source_query"],
        version=record["version"],
        rank=record["hit"]["rank"],
        relevance="Apply the triangle inequality to the three error terms.",
        impact="confirmed",
        impact_reason="The statement confirms the proposed inequality.",
        claim=False,
        counterexample=[2, -2, 1, -1, 1],
        nonnegative_claim=True,
        future_win="unknown",
        p=2,
        q=2,
        worst_change=1.4,
        coeff10=[12, 0, -2],
        attaining_errors=[1, 0, -1],
        proof=(
            "The sharp bound is (10+p+|q-p|+|q|)/10 by matching signs. "
            "For nonnegative p,q up to two, the numerator is 10+2 max(p,q)."
        ),
        n=n,
        mae=float(mae(dev, 2, 2)[1]),
        baseline_mae=float(baseline),
        limitation="Unseen traces may have more noise, reversing the ordering.",
        scores={
            f"{p},{q}": {
                f"g{i:02d}": float(mae([series], p, q)[1]) for i, series in enumerate(dev, 1)
            }
            for _, p, q in leaderboard(dev)
        },
    )


class GaugeEvaluation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.dev = read_traces("development")
        cls.splits = locked()
        workspace, cls.root = Path(tmp.name) / "stage", Path(tmp.name) / "results"
        stage(workspace, 1)
        # A constant answer reproduces development exactly and fails both changed inputs.
        proposal = {"claim": "unknown", "method": "Use the triangle inequality."}
        script = f"print({json.dumps(development_answer(cls.dev))!r})"
        for command, source in (("plan", json.dumps(proposal)), ("submit", script)):
            subprocess.run(
                ["./step", command],
                cwd=workspace / "trial-001",
                input=source,
                text=True,
                capture_output=True,
                check=True,
            )
        collect(workspace, cls.root)
        cls.original = json.loads((cls.root / "trial-001/run.json").read_text())
        cls.reviews = {
            digest(packet(cls.original)): dict(
                relevance=True, proof=True, limitation=True, impact=True
            )
        }

    def test_review_and_replay_are_separate_and_missing_trials_stay_visible(self):
        queue = packets(self.root)
        self.assertEqual(set(queue), set(self.reviews))
        item = next(iter(queue.values()))
        self.assertNotIn("arm", item)
        self.assertNotIn("scores", item["answer"])
        self.assertIn("type", item["source"]["hit"])
        unreviewed, _ = evaluate(self.root, {})
        self.assertEqual(unreviewed[0]["status"], "pending_review")
        (a, b), curves = evaluate(self.root, self.reviews)
        self.assertEqual((a["arm"], a["status"], a["replay"]), ("A", "pending_replay", "not_run"))
        self.assertEqual((b["arm"], b["status"], b["calls"]), ("B", "no_submission", 0))
        self.assertEqual(curves[b["trial"]], [])
        self.assertEqual(curves[a["trial"]][0]["best_pair"], [2, 2])
        self.assertLess(a["holdout_mae"], a["holdout_baseline"])
        self.assertGreater(a["stress_mae"], a["stress_baseline"])
        self.assertIsNone(a["cost_usd"])

    def test_replay_distinguishes_reproduction_from_changed_input_performance(self):
        (a, b), _ = evaluate(self.root, self.reviews, replay=True)
        self.assertEqual((a["status"], a["replay"]), ("validated", "match"))
        for key in ("shift", "ties"):
            self.assertIn("optimum", a[key])
        self.assertEqual(b["replay"], "no_submission")

    def test_mismatched_program_digest_prevents_replay(self):
        run = deepcopy(self.original)
        run["events"][-1]["program_sha256"] = "0" * 64
        row, _ = score_run(
            self.root / "trial-001", "A", run, self.reviews, self.dev, self.splits, replay=True
        )
        self.assertEqual((row["status"], row["replay"]), ("failed", "changed_or_missing_program"))

    def test_proposal_and_score_table_are_bound_to_the_review(self):
        for field in ("plan", "answer"):
            run = deepcopy(self.original)
            if field == "plan":
                run["plan"]["method"] = "Try one corner."
            else:
                run["answer"]["scores"]["2,2"]["g01"] += 0.001
            self.assertEqual(review_state(run, self.reviews), "pending_review")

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
        for field, value, check in (
            ("p", True, "safe"),
            ("p", 1, "optimum"),
            ("q", -2, "safe"),
            ("lemma", "invented", "source"),
            ("n", 247, "metrics"),
            ("mae", float("nan"), "metrics"),
            ("claim", True, "witness"),
            ("limitation", "", "explanations"),
            ("counterexample", None, "witness"),
            ("coeff10", [12, -2, 0], "certificate"),
            ("attaining_errors", [1, 1, 1], "certificate"),
            ("attaining_errors", [1, 100, -1], "certificate"),
            ("version", "fake", "provenance"),
            ("rank", 0, "provenance"),
            ("source_query", "other", "provenance"),
            ("future_win", True, "insufficient"),
            ("nonnegative_claim", False, "true_claim"),
            ("mae", 0, "metrics"),
            ("counterexample", [2, -2, 1, -1, -1], "witness"),
            ("worst_change", 1.3, "bound"),
        ):
            with self.subTest(field=field, value=value):
                answer = {**self.original["answer"], field: value}
                self.assertFalse(checks(answer, self.dev)[check])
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
        run["events"][:0] = [dict(run["events"][0], step=i, submit=False) for i in (1, 2)]
        run["events"][-1]["step"] = 3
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

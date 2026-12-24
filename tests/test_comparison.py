import json
import tempfile
import unittest

from leanresearch import research
from leanresearch.evidence import compare


def experiment(key, candidate, result):
    return dict(
        id=key,
        kind="experiment",
        status="ok",
        inputs=dict(candidate=candidate, evaluator={"name": "measure", "sha256": "abc"}),
        sources=[],
        result=result,
    )


def analyze(*entries, directions=None):
    return compare(entries, [e["id"] for e in entries], analyze=True, directions=directions)


class ComparisonTests(unittest.TestCase):
    def test_analysis_reopens_without_running_or_recording_anything(self):
        calls = []

        def measure(candidate):
            gain = candidate["model"]["gain"]
            calls.append(gain)
            return dict(mae=4 - gain, offset=gain, data="same", passed=bool(gain), count=10)

        with tempfile.TemporaryDirectory() as root:
            study = research.open("power", "forecast", root=root, question="Lower error?")
            trial = study.experiment({"model": {"gain": 1}}, run=measure, key="trial")
            base = study.experiment({"model": {"gain": 0}}, run=measure, key="base")
            reopened = research.open("power", "forecast", root=root)
            ids = ["base", "trial"]
            report = reopened.compare(ids, analyze=True, directions={"mae": "min"})
            self.assertEqual(report["baseline"], "base")
            self.assertEqual(report["directions"], {"mae": "min"})
            self.assertEqual(report["rows"], study.compare(ids))
            self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
            self.assertEqual(study.entries(), [trial, base])
            self.assertEqual(calls, [1, 0])
        (pair,) = report["comparisons"]
        self.assertEqual(pair["id"], "trial")
        self.assertEqual(pair["changes"], [dict(path=["model", "gain"], before=0, after=1)])
        self.assertEqual(
            pair["metrics"],
            {
                "mae": dict(delta=-1, percent=-25),
                "offset": dict(delta=1, percent=None),
            },
        )
        self.assertIsNone(pair["tradeoff"])
        self.assertIn("split", " ".join(pair["warnings"]))
        self.assertIn("objective", " ".join(pair["warnings"]))
        self.assertNotIn("dataset", " ".join(pair["warnings"]))

    def test_tradeoff_requires_opposing_explicit_directions(self):
        a = experiment("a", 0, dict(metrics=dict(loss=10, return_pct=-4), count=3))
        b = experiment("b", 1, dict(metrics=dict(loss=8, return_pct=-5), count=3))
        for directions in (None, {"loss": "min"}, {"loss": "min", "return_pct": "min"}):
            (pair,) = analyze(a, b, directions=directions)["comparisons"]
            self.assertIsNone(pair["tradeoff"])
        (pair,) = analyze(a, b, directions={"loss": "min", "return_pct": "max"})["comparisons"]
        self.assertEqual(pair["tradeoff"], dict(improved=["loss"], worsened=["return_pct"]))
        self.assertEqual(pair["metrics"]["return_pct"], dict(delta=-1, percent=-25))

    def test_sensitivity_only_for_one_matched_change_including_nonbaseline_pairs(self):
        a = experiment("a", {"model": {"lag": 1}, "flag": True}, 7)
        b = experiment("b", {"model": {"lag": 2}, "flag": 1}, 5)
        c = experiment("c", {"model": {"lag": 4}, "flag": 1}, 2)
        b["inputs"].update(batch="sweep", slot=0)
        c["inputs"].update(batch="sweep", slot=1)
        report = analyze(a, b, c)
        self.assertEqual([x["id"] for x in report["comparisons"]], ["b", "c"])
        self.assertEqual(report["comparisons"][0]["metrics"]["value"]["delta"], -2)
        self.assertEqual(
            report["sensitivity"],
            [dict(ids=["b", "c"], path=["model", "lag"], before=2, after=4, deltas={"value": -3})],
        )

    def test_missing_and_null_parameters_and_literal_dotted_names_stay_distinct(self):
        a = experiment("a", {"x.y": None}, 7)
        b = experiment("b", {"x": {"y": 2}}, 4)
        (pair,) = analyze(a, b)["comparisons"]
        self.assertIn(dict(path=["x.y"], before=None), pair["changes"])
        self.assertIn(dict(path=["x"], after={"y": 2}), pair["changes"])

    def test_candidate_n_is_a_setting_but_result_n_is_sample_size(self):
        a = experiment("a", {"n": 2}, dict(metrics=dict(loss=3, n=10)))
        b = experiment("b", {"n": 4}, dict(metrics=dict(loss=2, n=10)))
        c = experiment("c", {"n": 6}, dict(metrics=dict(loss=2, n=9)))
        report = analyze(a, b, c)
        self.assertEqual(
            report["sensitivity"],
            [dict(ids=["a", "b"], path=["n"], before=2, after=4, deltas={"loss": -1})],
        )
        self.assertIn("count", " ".join(report["comparisons"][1]["warnings"]))

    def test_structural_changes_do_not_isolate_a_parameter(self):
        a = experiment("a", {"layers": [1, 2]}, 3)
        b = experiment("b", {"layers": [2, 4]}, 2)
        c = experiment("c", {"layers": {"a": 2, "b": 4}}, 1)
        self.assertEqual(analyze(a, b, c)["sensitivity"], [])

    def test_nested_metrics_cannot_hide_a_changed_split(self):
        a = experiment("a", 0, dict(metrics=dict(loss=3, split="train")))
        b = experiment("b", 1, dict(metrics=dict(loss=2, split="test")))
        report = analyze(a, b)
        self.assertIn("split differs", " ".join(report["comparisons"][0]["warnings"]))
        self.assertEqual(report["sensitivity"], [])

    def test_backtest_metadata_is_not_a_measurement(self):
        from leanresearch.experiments import backtest
        from dataclasses import asdict

        def case(key, horizon):
            fit = backtest(
                {"g": [1, 2, 4]}, {"persistence": lambda w: w[-1]}, history=1, horizon=horizon
            )
            return experiment(key, horizon, asdict(fit))

        (pair,) = analyze(case("a", 1), case("b", 2))["comparisons"]
        self.assertEqual(pair["metrics"], {})
        self.assertIn("No shared numeric metrics", pair["warnings"])

    def test_changed_conditions_keep_raw_deltas_but_suppress_interpretation(self):
        obs = {"loss": {"a": 2, "b": 4}}
        a = experiment("a", 0, dict(loss=3, rate=8, observations=obs))
        b = experiment("b", 1, dict(loss=2, rate=7, observations={"loss": {"a": 0, "b": 4}}))
        for key in ("dataset", "data", "fingerprint", "split", "objective", "evaluator", "count"):
            for value in (None, "changed"):
                with self.subTest(key=key, value=value):
                    where = "inputs" if key == "evaluator" else "result"
                    left = dict(a, **{where: {**a[where], key: "original"}})
                    right = dict(b, **{where: {**b[where], key: value}})
                    report = analyze(left, right, directions={"loss": "min", "rate": "max"})
                    (pair,) = report["comparisons"]
                    label = "dataset" if key in ("data", "fingerprint") else key
                    self.assertIn(f"{label} differs", " ".join(pair["warnings"]))
                    self.assertEqual(pair["metrics"]["loss"], dict(delta=-1, percent=-100 / 3))
                    self.assertIsNone(pair["tradeoff"])
                    self.assertEqual(report["sensitivity"], [])

    def test_metadata_in_candidate_compared_even_when_result_conditions_match(self):
        a = experiment("a", {"split": "train"}, dict(dataset="x", loss=1))
        b = experiment("b", {"split": "test"}, dict(dataset="x", loss=2))
        report = analyze(a, b)
        self.assertIn("split", " ".join(report["comparisons"][0]["warnings"]))
        self.assertEqual(report["sensitivity"], [])

    def test_paired_contributions_use_observation_keys_and_distinguish_reversal_from_tie(self):
        a = experiment("a", 0, dict(mae=3, observations={"mae": {"a": 6, "b": 3, "c": 0}}))
        b = experiment("b", 1, dict(mae=2, observations={"mae": {"c": 4, "a": 2, "b": 0}}))
        (pair,) = analyze(a, b)["comparisons"]
        self.assertEqual(
            pair["metrics"]["mae"]["paired"],
            dict(n=3, leave_one_out=dict(min=-3.5, max=0.5, reversals=["a"], ties=["b"])),
        )

    def test_unsupported_pairings_do_not_hide_mismatched_cases_or_imply_robustness(self):
        a = experiment("a", 0, dict(mae=2, observations={"mae": {"a": 1, "b": 3}}))
        for cases in ({"a": 1, "c": 3}, {"a": 1, "b": 4}, {"a": True, "b": 3}, [1, 3], None):
            with self.subTest(cases=cases):
                b = experiment("b", 1, dict(mae=2, observations={"mae": cases}))
                (pair,) = analyze(a, b)["comparisons"]
                self.assertNotIn("paired", pair["metrics"]["mae"])
                self.assertIn("mae", " ".join(pair["warnings"]))

    def test_identical_single_case_does_not_support_leave_one_out(self):
        a = experiment("a", 0, dict(mae=2, observations={"mae": {"a": 2}}))
        b = experiment("b", 1, dict(mae=1, observations={"mae": {"a": 1}}))
        (pair,) = analyze(a, b)["comparisons"]
        self.assertNotIn("paired", pair["metrics"]["mae"])
        self.assertIn("two observations", " ".join(pair["warnings"]))

    def test_rounding_tolerance_cannot_reverse_the_reported_delta(self):
        x = 1e12
        a = experiment("a", 0, dict(mae=x, observations={"mae": {"a": x, "b": x}}))
        cases = {"a": x - 0.25, "b": x - 0.25}
        b = experiment("b", 1, dict(mae=x + 0.25, observations={"mae": cases}))
        report = analyze(a, b)
        (pair,) = report["comparisons"]
        self.assertNotIn("paired", pair["metrics"]["mae"])
        self.assertEqual(report["sensitivity"], [])

    def test_unrecognized_observation_shape_warns_instead_of_guessing(self):
        a = experiment("a", 0, dict(mae=4, observations={"a": 2, "b": 6}))
        b = experiment("b", 1, dict(mae=3, observations={"a": 5, "c": 1}))
        report = analyze(a, b)
        (pair,) = report["comparisons"]
        self.assertIn("observations", " ".join(pair["warnings"]))
        self.assertEqual(report["sensitivity"], [])

    def test_nonfinite_derived_numbers_do_not_escape_to_json(self):
        a = experiment("a", 0, dict(loss=-1e308, tiny=1e-300))
        b = experiment("b", 1, dict(loss=1e308, tiny=1e300))
        report = analyze(a, b)
        self.assertEqual(json.loads(json.dumps(report, allow_nan=False)), report)
        (pair,) = report["comparisons"]
        self.assertNotIn("loss", pair["metrics"])
        self.assertEqual(pair["metrics"]["tiny"], dict(delta=1e300, percent=None))

    def test_direction_validation_and_missing_numerical_evidence(self):
        a = experiment("a", 0, dict(mae=2, passed=True))
        b = experiment("b", 1, dict(mae="2", passed=False))
        (pair,) = analyze(a, b, directions={"mae": "min"})["comparisons"]
        self.assertEqual(pair["metrics"], {})
        self.assertIn("mae", " ".join(pair["warnings"]))
        for bad in (["mae"], {"mae": "smaller"}, {"": "max"}, {1: "max"}):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                analyze(a, b, directions=bad)
        with self.assertRaises(ValueError):
            compare([a, b], ["a", "b"], directions={"mae": "min"})
        with self.assertRaises(ValueError):
            compare([a, b], ["a", "a"], analyze=True)

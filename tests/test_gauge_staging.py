"""Public practice inputs and trial isolation for the matched gauge benchmark."""
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
import unittest

from benchmarks.gauge.collect import collect
from benchmarks.gauge.prepare import prepare, read_assignments, stage


def invoke(path, *args, source):
    return subprocess.run(
        ["./step", *args], input=source, cwd=path, text=True, capture_output=True, timeout=20
    )


class GaugeStaging(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name) / "stage"
        self.trials = stage(self.directory, 2)

    def test_matched_inputs_and_isolated_treatments(self):
        self.assertEqual(self.trials, read_assignments(self.directory))
        self.assertEqual([x["arm"] for x in self.trials.values()], list("ABBA"))
        for name, metadata in self.trials.items():
            trial = self.directory / name
            brief = (trial / "brief.md").read_text()
            guide = (trial / "SKILL.md").read_bytes()
            self.assertIn(guide.decode(), brief)
            self.assertEqual(
                sha256(guide).hexdigest(),
                "86667be0538fc73fde2fe5a9f5637ba074dc6c19a51018a1f911d14416a258fe",
            )
            self.assertEqual(len(list((trial / "library").glob("*.json"))), 6)
            self.assertFalse((trial / "holdout.json").exists())
            self.assertFalse((trial / "oracle.py").exists())
            self.assertNotIn("246 development", brief)
            self.assertNotIn("gauge_reviewed", brief)
            self.assertEqual("run_reviewed" in brief, metadata["arm"] == "B")
            self.assertEqual((trial / "leanresearch").is_dir(), metadata["arm"] == "B")
            if metadata["arm"] == "B":
                self.assertIn('objective["criteria"]', brief)
                self.assertIn('audit("selection", view)', brief)
                self.assertIn("cat tools.md", brief)
                self.assertIn("formalization", brief)
                self.assertNotIn("### Selective repair", brief)
                reference = (trial / "tools.md").read_text()
                self.assertIn("# Reviewed workflow", reference)
                self.assertIn("### Selective repair", reference)
                self.assertNotIn("246 development", reference)
                self.assertNotIn("gauge_reviewed", reference)
            else:
                self.assertNotIn("cat tools.md", brief)
                self.assertFalse((trial / "tools.md").exists())
        a, b = [self.directory / trial for trial in list(self.trials)[:2]]
        for file in ("task.md", "evidence.md", "development.json", "SKILL.md"):
            self.assertEqual((a / file).read_bytes(), (b / file).read_bytes())

    def test_refuse_unknown_conditions_and_incomplete_blocks(self):
        with self.assertRaises(ValueError):
            prepare(self.directory / "extra", "unknown")
        manifest = self.directory / "assignments.json"
        current = json.loads(manifest.read_text())
        for wrong in (
            self.trials,
            dict(current, conditions={"A": "base", "B": "skill"}),
            dict(current, trials={"trial-001": self.trials["trial-001"]}),
            dict(current, trials=dict(self.trials, extra={"block": 1, "arm": "extra"})),
        ):
            manifest.write_text(json.dumps(wrong))
            with self.assertRaises(ValueError):
                collect(self.directory, self.directory.parent / "results")

    def test_both_trials_require_one_plan_and_allow_six_attempts(self):
        plan = json.dumps(dict(claim="unknown", method="Bound the error"))
        for name in list(self.trials)[:2]:
            trial = self.directory / name
            self.assertNotEqual(invoke(trial, source="pass").returncode, 0)
            self.assertNotEqual(invoke(trial, "plan", source="{}").returncode, 0)
            self.assertEqual(invoke(trial, "plan", source=plan).returncode, 0)
            self.assertNotEqual(invoke(trial, "plan", source=plan).returncode, 0)
            probe = invoke(
                trial,
                source="import z3, importlib.util; print(importlib.util.find_spec('leanresearch') is not None)",
            )
            self.assertEqual(probe.returncode, 0, probe.stderr)
            self.assertEqual(probe.stdout.strip(), str(self.trials[name]["arm"] == "B"))
            for _ in range(5):
                self.assertNotEqual(invoke(trial, source="raise ValueError").returncode, 0)
            self.assertIn("Budget exhausted", invoke(trial, "submit", source="print('{}')").stderr)
            self.assertEqual(len((trial / "log.jsonl").read_text().splitlines()), 6)

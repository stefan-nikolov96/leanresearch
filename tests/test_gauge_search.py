"""Public search access is shared. Searches and citations stay local to each trial."""
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from benchmarks.gauge.collect import collect, packets
from benchmarks.gauge.evaluate import evaluate
from benchmarks.gauge.oracle import read_traces
from benchmarks.gauge.prepare import stage
from tests.test_discovery import HIT, response
from tests.test_gauge_evaluation import development_answer
from tests.test_gauge_staging import invoke


class GaugeSearch(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.work = Path(tmp.name) / "stage"
        self.results = self.work.parent / "results"
        self.a = self.work / "trial-001"
        self.b = self.work / "trial-002"

    def plan(self, trial):
        plan = json.dumps(dict(claim="unknown", method="Check equality cases."))
        self.assertEqual(invoke(trial, "plan", source=plan).returncode, 0)

    def test_search_only_between_plan_and_submission_in_both_arms(self):
        stage(self.work, 1, offline=True)
        for trial in (self.a, self.b):
            self.assertIn("Offline practice", (trial / "brief.md").read_text())
            snapshot = json.loads(next((trial / "library").glob("*.json")).read_text())
            query = snapshot["query"]
            self.assertNotEqual(invoke(trial, "search", source=query).returncode, 0)
            self.plan(trial)
            miss = invoke(trial, "search", source="A new mathematical question")
            self.assertIn("not cached", miss.stderr)
            cached = invoke(trial, "search", source=query)
            self.assertEqual(cached.returncode, 0, cached.stderr)
            self.assertEqual(json.loads(cached.stdout), snapshot)
            code = "import os; assert os.environ['LEANRESEARCH_OFFLINE'] == '1'; print('{}')"
            self.assertEqual(invoke(trial, "submit", source=code).returncode, 0)
            self.assertNotEqual(invoke(trial, "search", source=query).returncode, 0)
        collect(self.work, self.results)
        rows, _ = evaluate(self.results, {})
        for row in rows:
            self.assertEqual((row["calls"], row["searches"], row["search_failures"]), (1, 2, 1))
            self.assertEqual(row["live_searches"], 0)

    def test_one_batch_records_each_distinct_question_with_independent_outcomes(self):
        stage(self.work, 1, offline=True)
        for trial in (self.a, self.b):
            self.plan(trial)
            saved = json.loads(next((trial / "library").glob("*.json")).read_text())
            queries = ["missing", saved["query"], "missing"]
            result = invoke(trial, "search", source=json.dumps(queries))
            self.assertEqual(result.returncode, 0, result.stderr)
            missing, found = json.loads(result.stdout)
            self.assertIn("not cached", missing["error"])
            self.assertEqual(found["result"], saved)
        collect(self.work, self.results)
        for row in evaluate(self.results, {})[0]:
            self.assertEqual((row["calls"], row["searches"], row["search_failures"]), (0, 2, 1))

    @patch.dict(os.environ, {"LEANRESEARCH_OFFLINE": "0"})
    @patch("leanresearch.discovery.urlopen")
    def test_new_source_binds_to_trial_and_replays_without_network(self, network):
        from leanresearch.discovery import trial_search

        stage(self.work, 1)
        self.assertIn("Live Lean Finder", (self.a / "brief.md").read_text())
        self.plan(self.a)
        self.plan(self.b)
        query = "Absolute value of a product of two real numbers"
        network.side_effect = [response(), response(HIT)]
        trial_search("Weaker relation", root=self.a)
        result = trial_search(query, root=self.a)
        answer = development_answer(read_traces("development"))
        answer.update(lemma=HIT["formal_name"], source_query=query, rank=1, version=result.version)
        code = f"print({json.dumps(answer)!r})"
        # Replay must restore both the new hit and the empty first response.
        submitted = invoke(
            self.a,
            "submit",
            source="from pathlib import Path\n"
            "assert len(list(Path('library').glob('*.json'))) == 8\n" + code,
        )
        self.assertEqual(submitted.returncode, 0, submitted.stderr)
        self.assertEqual(invoke(self.b, "submit", source=code).returncode, 0)
        collect(self.work, self.results)
        queue = list(packets(self.results).values())
        self.assertEqual(
            [x["source"]["hit"]["formal_name"] for x in queue if x["source"]], [answer["lemma"]]
        )
        (a, b), _ = evaluate(self.results, {}, replay=True)
        self.assertEqual((a["live_searches"], a["searches"]), (2, 2))
        self.assertEqual((a["failed_checks"], a["replay"]), ("", "match"))
        self.assertIn("provenance", b["failed_checks"])
        self.assertEqual(network.call_count, 2)
        archive = self.results / self.a.name / "run.json"
        run = json.loads(archive.read_text())
        name = next(iter(run["snapshots"]))
        run["snapshots"][name] += " "
        archive.write_text(json.dumps(run))
        with self.assertRaisesRegex(ValueError, "Snapshot differs"):
            evaluate(self.results, {}, replay=True)

    @patch.dict(os.environ, {"LEANRESEARCH_OFFLINE": "1"})
    def test_explicit_offline_setting_controls_both_briefs_even_after_staging(self):
        stage(Path(os.path.relpath(self.work)), 1)
        for directory in (self.a, self.b):
            brief = (directory / "brief.md").read_text()
            self.assertIn(str(directory.resolve()), brief)
            self.assertIn("Offline practice", brief)
            self.assertFalse((directory / ".online").exists())

    def test_collector_rejects_altered_sources(self):
        stage(self.work, 1, offline=True)
        self.plan(self.a)
        path = next((self.a / "library").glob("*.json"))
        self.assertEqual(
            invoke(self.a, "search", source=json.loads(path.read_text())["query"]).returncode, 0
        )
        path.write_text(path.read_text() + " ")
        with self.assertRaisesRegex(ValueError, "snapshot"):
            collect(self.work, self.results)

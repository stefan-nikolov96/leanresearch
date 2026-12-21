"""One definition of success from problem input through the confirmed handoff."""

from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from leanresearch.projects import Project
from leanresearch.reviewed import Study
from tests.reviewed_cases import OBJECTIVE, PROBLEM, measure


class ProblemTests(unittest.TestCase):
    def study(self, **settings):
        return Study("study.db", "test", tools=dict(experiment=dict, measure=measure), **settings)

    def test_one_definition_and_one_saved_objective(self):
        criteria = [dict(field="coverage", op="==", threshold=1)]
        with TemporaryDirectory() as tmp:
            project = Project(Path(tmp), "gauges")
            project.create("Forecasts")
            project.problem("errors", **PROBLEM, criteria=criteria, metric_bound=0)
            problem = project.describe()["problems"]["errors"]
            study = self.study(problem=problem)
            legacy = self.study(objective=dict(OBJECTIVE, criteria=criteria, metric_bound=0))
            self.assertEqual(study._spec, legacy._spec)
            self.assertEqual(problem["acceptance"], OBJECTIVE["success"])

    def test_conflicting_or_incomplete_inputs_fail_before_execution(self):
        for inputs in [
            {},
            dict(problem=PROBLEM, objective=OBJECTIVE),
            dict(problem=dict(PROBLEM, question="different question")),
            dict(problem=dict(PROBLEM, acceptance=" ")),
            dict(problem=dict(PROBLEM, criteria=[{}])),
            dict(problem=dict(PROBLEM, metric_bound=False)),
            dict(problem={k: v for k, v in PROBLEM.items() if k != "baseline"}),
        ]:
            with self.subTest(inputs=inputs), self.assertRaises(ValueError):
                self.study(**inputs)

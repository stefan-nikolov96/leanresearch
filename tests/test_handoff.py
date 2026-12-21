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

    def test_direct_evidence_requires_the_right_tools_and_rules(self):
        basic = dict(objective="Bound x", acceptance="Prove x < 5.", constraints="x is a digit.")
        for kind in ("proof", "computation"):
            problem = dict(basic, evidence=kind)
            Study("unused.db", "test", problem=problem, tools={"verification": dict})
            with self.assertRaisesRegex(ValueError, "verification"):
                self.study(problem=problem)
        for extra in (
            dict(evidence="missing"),
            dict(evidence="proof", metric="MAE", baseline="keep"),
            dict(evidence="proof", criteria=[dict(field="value", op="==", threshold=3)]),
            dict(evidence="computation", metric_bound=4),
            dict(evidence="computation", criteria=[dict(field="wrong", op=">", threshold=1)]),
            dict(evidence="proof", requirements={"implementation": "skip this"}),
        ):
            with self.subTest(extra=extra), self.assertRaises(ValueError):
                Study(
                    "unused.db", "test", problem=dict(basic, **extra), tools={"verification": dict}
                )


class RequirementTests(unittest.TestCase):
    def test_machine_verification_requires_a_matching_checked_statement(self):
        from leanresearch.requirements import verification_error

        claim = dict(domain="n in [0,3]", claim="n² ≤ 9")
        proof = dict(status="proved", mode="prove", checked=claim)
        self.assertIsNone(verification_error(claim, proof, "proof"))
        for result in [
            dict(status="proved"),
            dict(proof, checked=dict(claim, domain="n in [0,4]")),
            dict(proof, checked=dict(claim, claim="n² ≤ 8")),
            dict(proof, mode="exists"),
        ]:
            with self.subTest(result=result):
                self.assertTrue(verification_error(claim, result, "proof"))
                self.assertTrue(verification_error(claim, result, "empirical"))

    def test_mismatched_results_never_label_a_rejected_branch(self):
        from leanresearch.findings import outcome
        from leanresearch.requirements import verification_error

        claim = dict(domain="n in [0,3]", claim="n² ≤ 9")
        for status in ("proved", "refuted"):
            proof = dict(mode="prove", status=status, checked=dict(claim, claim="n² ≤ 8"))
            dossier = dict(formalization=claim, verification=proof, comments=[], status="rejected")
            state = dict(
                spec=dict(origin=dict(callbacks=3)), dossiers={"x": dossier}, status="retained"
            )
            self.assertNotIn("verification", outcome(state, "x", "branch"))
            self.assertIn("exact", verification_error(claim, proof, "proof"))

    def test_experiment_and_proof_can_each_reference_a_tested_program(self):
        from leanresearch.solution import _implementation

        dossier = dict(design=dict(inputs={"lag": 2}))
        source = dict(verification_step=0, experiment_step=1)
        proof = dict(path="proof.py", sha256="2" * 64)
        trial = dict(path="evaluate.py", sha256="3" * 64)

        def project(path):
            rows = [
                dict(data=dict(result=dict(artifact=ref)))
                for ref in (proof, dict(trial, path=path))
            ]
            return _implementation(dossier, source, rows)

        output = project(trial["path"])
        self.assertEqual(output["artifact"], trial)
        self.assertEqual(output["verification_artifact"], proof)
        for path in ("../private", "/private", "https://private", "C:\\private", ""):
            with self.subTest(path=path):
                output = project(path)
                self.assertNotIn("artifact", output)
                self.assertEqual(output["verification_artifact"], proof)

    def test_every_condition_and_implementation_need_evidence(self):
        from leanresearch.requirements import requirements, validate_selection

        objective = dict(OBJECTIVE, requirements=dict(sites="No site loses"))
        rules = requirements(objective)
        view = dict(
            objective=objective,
            requirements=rules,
            design=dict(protocol="Replay the paired lags", inputs=dict(lag=2)),
            measurement=dict(value=2, reference=3, losses=0),
        )

        def check(name, explanation, *refs):
            return dict(statement=rules[name], passed=True, check=explanation, refs=list(refs))

        checks = dict(
            objective=check(
                "objective", "The reversal is evaluated on the matched lags.", "design.protocol"
            ),
            acceptance=check(
                "acceptance",
                "Error fell from 3 to 2.",
                "measurement.value",
                "measurement.reference",
            ),
            constraints=check("constraints", "Only lag two was used.", "design.inputs"),
            sites=check("sites", "No series lost accuracy.", "measurement.losses"),
            implementation=check(
                "implementation",
                "The input lag and replay determine each prediction.",
                "design.protocol",
                "design.inputs",
            ),
        )
        validate_selection(view, dict(checks=checks))
        for path in (
            "objective.success",
            "objective.question",
            "requirements.acceptance",
            "objective.requirements.sites",
            "sites",
            rules["constraints"],
        ):
            comments = [dict(status="qualified", claim=path)]
            with self.subTest(claim=path), self.assertRaisesRegex(ValueError, "mandatory"):
                validate_selection(dict(view, comments=comments), dict(checks=checks))
        for name in checks:
            with self.subTest(missing=name), self.assertRaises(ValueError):
                validate_selection(
                    view, dict(checks={k: v for k, v in checks.items() if k != name})
                )
        for field in [
            dict(statement="Most sites win"),
            dict(refs=["objective.success"]),
            dict(refs=["measurement.missing"]),
            dict(passed=False),
            dict(passed=1),
            dict(check="PASS"),
        ]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                validate_selection(
                    view, dict(checks=dict(checks, sites=dict(checks["sites"], **field)))
                )
        with self.assertRaises(ValueError):
            validate_selection(
                view,
                dict(
                    checks=dict(
                        checks,
                        implementation=dict(checks["implementation"], refs=["measurement.value"]),
                    )
                ),
            )

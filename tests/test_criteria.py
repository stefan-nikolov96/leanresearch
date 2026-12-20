import unittest

from leanresearch.criteria import evaluate_criteria, validate_criteria


class CriteriaTests(unittest.TestCase):
    def test_records_every_comparison_in_declared_order(self):
        criteria = [
            dict(field="winning_days", op=">=", threshold=3),
            dict(field="winning_days", op=">", threshold=3),
            dict(field="cost.fees", op="<=", threshold=0.5),
            dict(field="cost.fees", op="<", threshold=0.5),
            dict(field="net", op="==", threshold=0),
        ]
        measurement = dict(winning_days=3, cost=dict(fees=0.5), net=0.0)
        self.assertIsNone(validate_criteria(criteria))
        checks = evaluate_criteria(criteria, measurement)
        self.assertEqual(
            checks,
            [
                dict(criteria[0], actual=3, passed=True),
                dict(criteria[1], actual=3, passed=False),
                dict(criteria[2], actual=0.5, passed=True),
                dict(criteria[3], actual=0.5, passed=False),
                dict(criteria[4], actual=0.0, passed=True),
            ],
        )
        below = dict(winning_days=2, cost=dict(fees=0.25), net=-1.0)
        checks = evaluate_criteria(criteria, below)
        self.assertEqual([c["passed"] for c in checks], [False, False, True, True, False])

    def test_large_integers_are_compared_without_rounding(self):
        rule = dict(field="count", op=">", threshold=10**400)
        (check,) = evaluate_criteria([rule], {"count": 10**400 + 1})
        self.assertIs(check["passed"], True)

    def test_no_additional_requirements(self):
        self.assertIsNone(validate_criteria([]))
        self.assertEqual(evaluate_criteria([], {}), [])

    def test_rejects_malformed_criteria_before_measurement(self):
        rule = dict(field="net", op=">", threshold=0)
        for criteria in (
            None,
            rule,
            [None],
            [dict(field="net", op=">")],
            [dict(rule, passed=True)],
            [dict(rule, field=None)],
            [dict(rule, field=" ")],
            [dict(rule, field="cost..fees")],
            [dict(rule, op="!=")],
            [dict(rule, op=[])],
        ):
            with self.subTest(criteria=criteria), self.assertRaises(ValueError):
                validate_criteria(criteria)

    def test_only_finite_json_numbers_on_both_sides(self):
        rule = dict(field="net", op=">", threshold=0)
        for value in (True, False, None, "1", {}, [], float("inf"), -float("inf"), float("nan")):
            with self.subTest(value=value):
                with self.assertRaises(ValueError):
                    validate_criteria([dict(rule, threshold=value)])
                (check,) = evaluate_criteria([rule], {"net": value})
                self.assertIsNone(check["actual"])
                self.assertIs(check["passed"], False)

    def test_missing_or_unreachable_field_fails_closed(self):
        rule = dict(field="cost.fees", op="<", threshold=1)
        for measurement in ({}, {"cost": {}}, {"cost": 0}, {"cost": [0]}):
            with self.subTest(measurement=measurement):
                self.assertEqual(
                    evaluate_criteria([rule], measurement),
                    [dict(rule, actual=None, passed=False)],
                )

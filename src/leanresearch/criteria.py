"""Check precommitted numeric criteria against trusted measurements."""

import math
import operator


_COMPARISONS = {
    ">=": operator.ge,
    ">": operator.gt,
    "<=": operator.le,
    "<": operator.lt,
    "==": operator.eq,
}


def finite_number(value):
    return type(value) is int or (type(value) is float and math.isfinite(value))


def validate_criteria(criteria):
    """Reject malformed rules before the first measurement."""
    if not isinstance(criteria, list):
        raise ValueError("Expected a list of criteria")
    for rule in criteria:
        if not isinstance(rule, dict) or rule.keys() != {"field", "op", "threshold"}:
            raise ValueError("Each criterion needs field, op and threshold")
        field = rule["field"]
        if not isinstance(field, str) or not all(key.strip() for key in field.split(".")):
            raise ValueError("Invalid criterion field")
        if not isinstance(rule["op"], str) or rule["op"] not in _COMPARISONS:
            raise ValueError(f"Invalid comparison for {field}")
        if not finite_number(rule["threshold"]):
            raise ValueError(f"Expected a finite numeric threshold for {field}")


def evaluate_criteria(criteria, measurement):
    """Record every comparison, treating missing or nonnumeric observations as failures."""
    validate_criteria(criteria)
    checks = []
    for rule in criteria:
        actual = measurement
        for key in rule["field"].split("."):
            actual = actual.get(key) if isinstance(actual, dict) else None
        if not finite_number(actual):
            actual = None
        compare = _COMPARISONS[rule["op"]]
        passed = actual is not None and compare(actual, rule["threshold"])
        checks.append(dict(rule, actual=actual, passed=passed))
    return checks

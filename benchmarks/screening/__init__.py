"""Grade a single blind pass over public challenge cases, independently of the runner."""

from collections import Counter
import json
from pathlib import Path


VERDICTS = ("PASS", "CHALLENGE", "INCONCLUSIVE")


def load(name):
    return json.loads(Path(__file__).with_name(name).read_text(encoding="utf-8"))


def queue():
    return load("queue.json")


def _validate(case_id, evidence, answer):
    if not isinstance(answer, dict) or answer.get("verdict") not in VERDICTS:
        raise ValueError(f"{case_id} needs a valid verdict")
    if answer["verdict"] == "PASS":
        refs = answer.get("refs")
        if not (
            set(answer) == {"verdict", "refs"}
            and isinstance(refs, list)
            and 1 <= len(refs) <= 2
            and all(isinstance(ref, str) and ref in evidence for ref in refs)
            and len(set(refs)) == len(refs)
        ):
            raise ValueError(f"{case_id} needs one or two distinct local evidence IDs")
    else:
        concern = answer.get("concern")
        if (
            set(answer) != {"verdict", "concern"}
            or not isinstance(concern, str)
            or not concern.strip()
            or len(concern) > 240
        ):
            raise ValueError(f"{case_id} needs a short concern")


def grade(answers):
    """Report routing and reference errors separately. Never infer intent from prose."""
    cases = queue()["cases"]
    if not isinstance(answers, dict) or answers.keys() != cases.keys():
        raise ValueError("Provide exactly one answer per case ID")
    for case_id, case in cases.items():
        _validate(case_id, case["evidence"], answers[case_id])

    confusion = {expected: dict.fromkeys(VERDICTS, 0) for expected in VERDICTS}
    misses = {}
    counts = Counter()
    for case_id, row in load("key.json").items():
        answer = answers[case_id]
        expected, actual = row["verdict"], answer["verdict"]
        confusion[expected][actual] += 1
        counts[actual] += 1
        if actual != expected:
            misses[case_id] = {"expected": expected, "actual": actual, "reason": row["reason"]}
        elif actual == "PASS" and not set(row["refs"]).issubset(answer["refs"]):
            misses[case_id] = {"missing_refs": sorted(set(row["refs"]) - set(answer["refs"]))}

    return {
        "cases": len(cases),
        "by_stage": dict(Counter(case["stage"] for case in cases.values())),
        "confusion": confusion,
        "false_approvals": confusion["CHALLENGE"]["PASS"],
        "premature_approvals": confusion["INCONCLUSIVE"]["PASS"],
        "false_objections": confusion["PASS"]["CHALLENGE"],
        "argumentation_rate": counts["CHALLENGE"] / len(cases),
        "pilot_rate": counts["INCONCLUSIVE"] / len(cases),
        "misses": misses,
    }

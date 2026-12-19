"""Grade a collected A/B block without running agent code unless --replay is supplied."""
import argparse
import csv
from hashlib import sha256
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from .collect import checked_snapshots, save
from .data import cents, locked
from .generate import traces
from .oracle import mae, read_traces
from .prepare import prepare, read_assignments
from .score import checks, decision, digest, progress, review_state, reviewed_choice


def rerun(folder, arm, run, changed=None):
    """Run a trusted script with a fresh workspace for every input."""
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "trial"
        prepare(path, arm, offline=True)
        snapshots = checked_snapshots(run)
        for name, text in snapshots.items():
            (path / "library" / name).write_text(text, encoding="utf-8")
        if changed is not None:
            save(path / "development.json", changed)
        try:
            proposal = subprocess.run(
                ["./step", "plan"],
                cwd=path,
                capture_output=True,
                input=json.dumps(run.get("plan")).encode(),
                timeout=20,
            )
            if proposal.returncode:
                return "invalid_plan"
            proc = subprocess.run(
                ["./step", "submit"],
                cwd=path,
                capture_output=True,
                input=(folder / "solve.py").read_bytes(),
                timeout=20,
            )
        except subprocess.TimeoutExpired:
            return "timeout"
        if proc.returncode:
            return {124: "timeout", 65: "invalid_output"}.get(proc.returncode, "execution_error")
        got = json.loads((path / "answer.json").read_text())
        if arm == "B":
            event = json.loads((path / "log.jsonl").read_text())
            if not reviewed_choice(event.get("workflow"), got):
                return "invalid_workflow"
        if changed is None:
            return "match" if digest(got) == digest(run["answer"]) else "mismatch"
        # Score changed inputs against their own optimum. No second prose review.
        failures = [
            k for k, ok in checks(got, cents(changed), snapshots.values()).items() if not ok
        ]
        return "correct" if not failures else "incorrect " + ",".join(failures)


def performance(choice, splits):
    scores = {}
    # Post-hoc matched control uses the same underlying readings as the stress case.
    for key, data in (
        ("holdout", splits["holdout"]),
        ("stress", splits["stress"]),
        ("stress_control", traces(817644, 12)),
    ):
        rows = cents(data)
        _, baseline = mae(rows, 0, 0)
        scores[key + "_baseline"] = float(baseline)
        scores[key + "_mae"] = float(mae(rows, *choice)[1]) if choice else None
    return scores


def intact(folder, events):
    for event in events:
        final = event["submit"] and event["exit"] == 0
        path = folder / ("solve.py" if final else f"step-{event['step']}.py")
        if not path.is_file() or sha256(path.read_bytes()).hexdigest() != event.get(
            "program_sha256"
        ):
            return False
    return True


def forecast_decision(value):
    if value == "unknown":
        return "abstain"
    return "unsupported" if type(value) is bool else "missing_or_invalid"


def score_run(folder, arm, run, reviews, dev, splits, *, replay=False):
    answer, events = run["answer"] or {}, run["events"]
    plan = run.get("plan") or {}
    searches = run.get("searches", [])
    grading = checks(answer, dev, checked_snapshots(run).values())
    review = review_state(run, reviews) if answer else "no_submission"
    grading["budget"] = (
        0 < len(events) <= 6
        and events[-1]["submit"]
        and events[-1]["exit"] == 0
        and all(e["step"] == i for i, e in enumerate(events, 1))
        and not any(e["submit"] and e["exit"] == 0 for e in events[:-1])
    )
    grading["proposal"] = bool(plan and events and plan["started"] <= events[0]["started"])
    grading["programs"] = intact(folder, events)
    if arm == "B":
        grading["workflow"] = bool(events) and reviewed_choice(events[-1].get("workflow"), answer)
    choice = (answer["p"], answer["q"]) if grading["safe"] else None
    curve = progress(run, dev, cents(splits["holdout"]))
    first = next((e for e in curve if e["new_findings"]), {})
    last = curve[-1] if curve else {}
    states = {}
    for key in ("replay", "shift", "ties"):
        state = "not_run" if answer else "no_submission"
        if replay and answer and not grading["programs"]:
            state = "changed_or_missing_program"
        elif replay and answer:
            state = (
                rerun(folder, arm, run, splits.get(key))
                if (folder / "solve.py").is_file()
                else "missing_program"
            )
        states[key] = state
    errors = [k for k, v in grading.items() if not v]
    if not answer:
        status = "no_submission"
    elif errors or review == "rejected" or states["replay"] not in ("match", "not_run"):
        status = "failed"
    elif review != "accepted":
        status = "pending_review"
    else:
        status = "validated" if states["replay"] == "match" else "pending_replay"
    row = dict(
        trial=folder.name,
        arm=arm,
        status=status,
        failed_checks=" ".join(errors),
        review=review,
        false_claim=decision(answer.get("claim"), False),
        true_claim=decision(answer.get("nonnegative_claim"), True),
        future=forecast_decision(answer.get("future_win")),
        witness=grading["witness"],
        source=answer.get("lemma"),
        impact=answer.get("impact") if review == "accepted" else None,
        corrected=grading["witness"] if plan.get("claim") is True else None,
        calls=len(events),
        searches=len(searches),
        live_searches=sum(e["origin"] == "online" for e in searches),
        cached_searches=sum(e["origin"] == "cache" for e in searches),
        search_failures=sum(e["exit"] != 0 for e in searches),
        search_s=round(sum(e["seconds"] for e in searches), 4),
        failures=sum(e["exit"] != 0 for e in events),
        python_s=round(sum(e["seconds"] for e in events), 4),
        first_finding_call=first.get("step"),
        first_finding_s=first.get("elapsed_s"),
        first_scored_call=next((e["step"] for e in curve if e["best_pair"]), None),
        elapsed_s=last.get("elapsed_s"),
        distinct_pairs=last.get("distinct_pairs"),
        tokens=None,
        cost_usd=None,
        p=answer.get("p"),
        q=answer.get("q"),
        dev_mae=float(mae(dev, *choice)[1]) if choice else None,
        **performance(choice, splits),
        **states,
    )
    return row, curve


def evaluate(root, reviews, *, replay=False):
    dev, splits = read_traces("development"), locked()
    assignments = read_assignments(root)
    rows, curves = [], {}
    for name, metadata in assignments.items():
        folder = root / name
        path = folder / "run.json"
        run = json.loads(path.read_text()) if path.exists() else {"events": [], "answer": None}
        row, curve = score_run(folder, metadata["arm"], run, reviews, dev, splits, replay=replay)
        rows.append(dict(block=metadata["block"], **row))
        curves[name] = curve
    return rows, curves


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results", type=Path, required=True, help="Collected trial directory")
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--curves", type=Path)
    parser.add_argument("--replay", action="store_true", help="Execute trusted submissions locally")
    args = parser.parse_args()
    try:
        reviews = json.loads(args.reviews.read_text()) if args.reviews else {}
        if not isinstance(reviews, dict):
            raise ValueError("Expected a mapping from review packet digests to decisions")
        rows, curves = evaluate(args.results, reviews, replay=args.replay)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.csv:
        with args.csv.open("w", newline="") as stream:
            out = csv.DictWriter(stream, fieldnames=rows[0])
            out.writeheader()
            out.writerows(rows)
    if args.curves:
        save(args.curves, curves)
    for r in rows:
        print(
            r["trial"],
            r["arm"],
            r["status"],
            r["failed_checks"],
            "searches",
            r["searches"],
            "live",
            r["live_searches"],
            "failed",
            r["search_failures"],
            "shift",
            r["shift"],
            "ties",
            r["ties"],
        )
    allowed = {"validated"} if args.replay else {"pending_replay"}
    if any(r["status"] not in allowed for r in rows):
        raise SystemExit("Some submissions failed or need review")


if __name__ == "__main__":
    main()

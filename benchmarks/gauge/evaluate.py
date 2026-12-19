"""Collect, independently grade and optionally replay the gauge trials."""
from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from statistics import median
import subprocess
from tempfile import TemporaryDirectory

from leanresearch.journal import Journal

from .evidence import audit_journal
from .oracle import BASE, grade, mae, read_traces, sources
from .prepare import prepare


def collect(folder: Path, dest: Path):
    """Preserve exact final programs and command counts. Exclude machine-specific paths."""
    for workspace in sorted(folder.iterdir()):
        if not workspace.is_dir() or workspace.name[0] not in "ABC":
            continue
        target = dest / workspace.name
        target.mkdir(parents=True, exist_ok=False)
        log = workspace / "log.jsonl"
        events = [json.loads(e) for e in log.read_text().splitlines()] if log.exists() else []
        data = {"events": events, "answer": None}
        answer = workspace / "answer.json"
        if answer.exists():
            if not events or not events[-1]["submit"] or events[-1]["exit"] != 0:
                raise ValueError(f"Incomplete submission log for {target.name}")
            data["answer"] = json.loads(answer.read_text())
            program = workspace / f"step-{len(events)}.py"
            (target / "solve.py").write_bytes(program.read_bytes())
        (target / "run.json").write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
        db = workspace / "evidence.db"
        if db.exists():
            history = Journal(db).entries("trial")
            (target / "journal.json").write_text(
                json.dumps(history, indent=2, ensure_ascii=False) + "\n"
            )


def rerun(folder, answer):
    """Opt-in execution of reviewed scripts only. A temporary folder is not a sandbox."""
    with TemporaryDirectory() as d:
        path = Path(d) / "trial"
        prepare(path, folder.name[0])
        run = subprocess.run(
            ["./step", "submit"],
            cwd=path,
            input=(folder / "solve.py").read_bytes(),
            capture_output=True,
            timeout=20,
        )
        if run.returncode:
            print(folder.name, run.stderr.decode(errors="replace")[:400])
            return False
        return json.loads((path / "answer.json").read_text()) == answer


def evaluate(root, *, run_programs=False):
    dev, test = read_traces("development"), read_traces("holdout")
    declarations = sources()
    results = []
    for folder in sorted(p for p in root.iterdir() if p.is_dir() and (p / "run.json").exists()):
        data = json.loads((folder / "run.json").read_text())
        events, answer = data["events"], data["answer"] or {}
        checks = grade(answer, dev, declarations)
        if answer and (folder / "solve.py").stat().st_size != events[-1]["bytes"]:
            raise ValueError(f"Program length changed in {folder.name}")
        elapsed = (
            events[-1]["started"] + events[-1]["seconds"] - events[0]["started"] if events else None
        )
        journal = folder / "journal.json"
        evidence = (
            audit_journal(json.loads(journal.read_text()), answer, dev)
            if journal.exists()
            else None
        )
        passed = all(checks.values()) and 0 < len(events) <= 6
        if not passed:
            print(folder.name, "failed checks", [key for key, ok in checks.items() if not ok])
        results.append(
            dict(
                trial=folder.name,
                automatic_pass=passed,
                replayed=rerun(folder, answer) if answer and run_programs else None,
                journal_verified=evidence,
                invocations=len(events),
                failures=sum(e["exit"] != 0 for e in events),
                seconds=round(elapsed, 4) if elapsed is not None else None,
                python_seconds=round(sum(e["seconds"] for e in events), 4),
                submission_bytes=events[-1]["bytes"] if answer else None,
                p=answer.get("p"),
                q=answer.get("q"),
                development_mae=answer.get("mae"),
                holdout_mae=float(mae(test, answer["p"], answer["q"])[1])
                if checks["safe"]
                else None,
            )
        )
    if not results:
        raise ValueError("No trials found")
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect", type=Path, help="Directory of newly completed trials")
    parser.add_argument("--results", type=Path, default=BASE / "results")
    parser.add_argument("--csv", type=Path)
    parser.add_argument("--replay", action="store_true", help="Run trusted submissions as Python")
    args = parser.parse_args()
    if args.collect:
        collect(args.collect, args.results)
    rows = evaluate(args.results, run_programs=args.replay)
    if args.csv:
        with args.csv.open("w", newline="") as stream:
            writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
            writer.writeheader()
            writer.writerows(rows)
    for arm in "ABC":
        group = [r for r in rows if r["trial"].startswith(arm)]
        if not group:
            continue
        print(arm, "automatic passes", sum(r["automatic_pass"] for r in group), "/", len(group))
        for key in ("invocations", "failures", "seconds", "python_seconds", "submission_bytes"):
            vals = [r[key] for r in group if r[key] is not None]
            if vals:
                print(f"  {key} {median(vals):g} [{min(vals):g}, {max(vals):g}]")
    print("Holdout persistence MAE", float(mae(read_traces("holdout"), 0, 0)[1]))
    if any(
        not r["automatic_pass"]
        or r["replayed"] is False
        or (r["trial"].startswith("C") and not r["journal_verified"])
        for r in rows
    ):
        raise SystemExit("Some checks failed. See trial results.")


if __name__ == "__main__":
    main()

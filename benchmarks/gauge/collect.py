"""Close a block, including incomplete trials, and export a label-free review queue."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil

from .prepare import read_assignments
from .score import digest, packet


def save(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")


def findings(text):
    for line in text.splitlines():
        if line.startswith("FINDING "):
            try:
                yield json.loads(line.removeprefix("FINDING "))
            except ValueError:
                yield None


def collect(staged, dest):
    assignments = read_assignments(staged)
    dest.mkdir(parents=True, exist_ok=False)
    shutil.copyfile(staged / "assignments.json", dest / "assignments.json")
    for name in assignments:
        path, target = staged / name, dest / name
        target.mkdir()
        log = path / "log.jsonl"
        events = [json.loads(e) for e in log.read_text().splitlines()] if log.exists() else []
        plan = path / "plan.json"
        run = dict(
            events=events, plan=json.loads(plan.read_text()) if plan.exists() else None, answer=None
        )
        for i, event in enumerate(events, 1):
            script = path / f"step-{i}.py"
            if i != event["step"] or script.stat().st_size != event["bytes"]:
                raise ValueError(f"{name} step {i} does not match the execution log")
            event["program_sha256"] = sha256(script.read_bytes()).hexdigest()
            submitted = event["submit"] and event["exit"] == 0
            out = (path / f"step-{i}.out").read_text(errors="replace")
            if submitted:
                if i != len(events) or json.loads(out) != json.loads(
                    (path / "answer.json").read_text()
                ):
                    raise ValueError(f"{name} invalid submission log")
                run["answer"] = json.loads(out)
            else:
                event["findings"] = list(findings(out))
            shutil.copyfile(script, target / ("solve.py" if submitted else script.name))
        save(target / "run.json", run)


def packets(root):
    result = {}
    for trial in read_assignments(root):
        path = root / trial / "run.json"
        if not path.exists():
            continue
        run = json.loads(path.read_text())
        if run["answer"]:
            item = packet(run)
            result[digest(item)] = item
    return dict(sorted(result.items()))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("staged", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("queue", type=Path)
    args = parser.parse_args()
    collect(args.staged, args.dest)
    save(args.queue, packets(args.dest))

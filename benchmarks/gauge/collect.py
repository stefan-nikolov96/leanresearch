"""Close a block, including incomplete trials, and export a label-free review queue."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import shutil

from leanresearch.discovery import DiscoveryError, read_search

from .prepare import BASE, read_assignments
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


def checked_snapshots(run):
    """Check trial provenance again before grading, review and offline replay."""
    available = {f.name: f.read_text(encoding="utf-8") for f in (BASE / "library").glob("*.json")}
    snapshots = run.get("snapshots", {})
    added = set()
    submit = run["events"][-1]["started"] if run["answer"] is not None else float("inf")
    for event in run.get("searches", []):
        if not run["plan"] or not run["plan"]["started"] <= event["started"] <= submit:
            raise ValueError("Search outside research period")
        if event["exit"]:
            if event["origin"] != "error" or "snapshot" in event:
                raise ValueError("Invalid search failure")
            continue
        name = event["snapshot"]
        if event["origin"] == "online":
            if run.get("offline", True) or name in available or name not in snapshots:
                raise ValueError("Unexpected or missing online snapshot")
            if not re.fullmatch(r"[a-f0-9]{64}\.json", name):
                raise ValueError("Invalid snapshot name")
            available[name] = snapshots[name]
            added.add(name)
        elif event["origin"] != "cache" or name not in available:
            raise ValueError("Unrecorded search result")
        if (
            sha256(available[name].encode("utf-8")).hexdigest() != event["sha256"]
            or json.loads(available[name])["query"] != event["query"]
        ):
            raise ValueError("Snapshot differs from search log")
    if added != snapshots.keys():
        raise ValueError("Unlogged snapshot")
    return snapshots


def collect_searches(path, run, offline):
    """Preserve the exact text of each additional response once in run.json."""
    log = path / "searches.jsonl"
    searches = [json.loads(e) for e in log.read_text().splitlines()] if log.exists() else []
    frozen = {f.name: f.read_bytes() for f in (BASE / "library").glob("*.json")}
    library = {f.name: f for f in (path / "library").glob("*.json")}
    if any(k not in library or data != library[k].read_bytes() for k, data in frozen.items()):
        raise ValueError(f"{path.name} changed or missing frozen snapshot")
    snapshots = {}
    for name in library.keys() - frozen.keys():
        try:
            read_search(library[name])
        except DiscoveryError as exc:
            raise ValueError(str(exc)) from exc
        snapshots[name] = library[name].read_text(encoding="utf-8")
    run.update(offline=offline, searches=searches, snapshots=snapshots)
    checked_snapshots(run)


def collect(staged, dest):
    assignments = read_assignments(staged)
    offline = json.loads((staged / "assignments.json").read_text()).get("offline", True)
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
        collect_searches(path, run, offline)
        save(target / "run.json", run)


def packets(root):
    result = {}
    for trial in read_assignments(root):
        path = root / trial / "run.json"
        if not path.exists():
            continue
        run = json.loads(path.read_text())
        if run["answer"]:
            checked_snapshots(run)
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

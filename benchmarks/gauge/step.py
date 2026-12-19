#!/usr/bin/env python3
"""Measure a trusted local participant's Python invocations. This is not a sandbox."""
from dataclasses import asdict
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
import time

root = Path(__file__).resolve().parent
os.chdir(root)
proposal = root / "plan.json"
if sys.argv[1:] == ["plan"]:
    if proposal.exists():
        sys.exit("Proposal already recorded")
    data = json.load(sys.stdin)
    if (
        not isinstance(data, dict)
        or not (type(data.get("claim")) is bool or data.get("claim") == "unknown")
        or not isinstance(data.get("method"), str)
        or not data["method"].strip()
    ):
        sys.exit("Supply a boolean or unknown claim and a proposed method")
    with proposal.open("x") as stream:
        json.dump(
            {"started": time.time(), "claim": data["claim"], "method": data["method"]}, stream
        )
    print("Proposal recorded. Six Python invocations remain.")
    sys.exit(0)
if not proposal.exists():
    sys.exit("Record the proposal with ./step plan first")

if (root / "answer.json").exists():
    sys.exit("Submission is final")
submit = sys.argv[1:] == ["submit"]
if not submit and sys.argv[1:] not in ([], ["search"]):
    sys.exit("Usage: ./step [plan|search|submit] < input")
count = len(list(root.glob("step-*.py"))) + 1
if count > 6:
    sys.exit("Budget exhausted")
if sys.argv[1:] == ["search"]:
    # Only the outer wrapper has live access. A's submitted interpreter still uses -S.
    from leanresearch.discovery import DiscoveryError, trial_search

    try:
        result = trial_search(sys.stdin.read(), root=root, online=(root / ".online").exists())
    except (DiscoveryError, ValueError, OSError) as exc:
        sys.exit(f"Lean Finder search failed: {exc}")
    print(json.dumps(asdict(result), ensure_ascii=False))
    sys.exit(0)

program = sys.stdin.buffer.read()
name = f"step-{count}"
script = root / (name + ".py")
script.write_bytes(program)
start = time.time()
tick = time.monotonic()
reviewed = (root / "leanresearch").is_dir()
env = {
    "PATH": os.defpath,
    "PYTHONIOENCODING": "utf-8",
    "LEANRESEARCH_OFFLINE": "1",
}
if not reviewed:
    env["PYTHONPATH"] = str(root / ".dependencies")
try:
    proc = subprocess.run(
        [sys.executable, "-B", "-s" if reviewed else "-S", script.name],
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=15,
        env=env,
    )
    code, out, err = proc.returncode, proc.stdout, proc.stderr
except subprocess.TimeoutExpired as exc:
    code, out, err = 124, exc.stdout or b"", b"Timed out after 15 seconds"
duration = time.monotonic() - tick
if submit and code == 0:
    try:
        answer = json.loads(out)
        if not isinstance(answer, dict):
            raise ValueError("Answer should be one JSON object")
        (root / "answer.json").write_bytes(out)
    except ValueError as exc:
        code = 65
        err += f"\nInvalid submission: {exc}".encode()
entry = dict(
    step=count, submit=submit, exit=code, started=start, seconds=duration, bytes=len(program)
)
# Collect only this submission's journal, outside the label-free answer.
database = script.with_suffix(".db")
if reviewed and submit and code == 0 and database.is_file():
    try:
        with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
            rows = db.execute("SELECT kind, data FROM evidence WHERE run='trial' ORDER BY id")
            entry["workflow"] = [dict(kind=kind, data=json.loads(data)) for kind, data in rows]
    except (sqlite3.Error, ValueError):
        entry["workflow"] = []
with (root / "log.jsonl").open("a") as log:
    print(json.dumps(entry), file=log)
(root / (name + ".out")).write_bytes(out)
(root / (name + ".err")).write_bytes(err)
sys.stdout.buffer.write(out[:10000])
sys.stderr.buffer.write(err[:3000])
print(f"\nInvocation {count}/6, exit {code}.", file=sys.stderr)
sys.exit(code)

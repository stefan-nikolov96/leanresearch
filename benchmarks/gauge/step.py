#!/usr/bin/env python3
"""Measure a trusted local participant's Python invocations. This is not a sandbox."""
import json
import os
from pathlib import Path
import subprocess
import sys
import time

root = Path(__file__).resolve().parent
os.chdir(root)
submit = sys.argv[1:] == ["submit"]
if not submit and sys.argv[1:]:
    sys.exit("Usage: ./step [submit] < code.py")
if (root / "answer.json").exists():
    sys.exit("Submission is final")
count = len(list(root.glob("step-*.py"))) + 1
if count > 6:
    sys.exit("Budget exhausted")
program = sys.stdin.buffer.read()
name = f"step-{count}"
script = root / (name + ".py")
script.write_bytes(program)
start = time.time()
tick = time.monotonic()
env = {
    "PYTHONPATH": (root / ".deps").read_text().strip(),
    "PATH": os.defpath,
    "PYTHONIOENCODING": "utf-8",
}
try:
    proc = subprocess.run(
        [sys.executable, "-B", "-S", script.name],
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
with (root / "log.jsonl").open("a") as log:
    print(json.dumps(entry), file=log)
(root / (name + ".out")).write_bytes(out)
(root / (name + ".err")).write_bytes(err)
sys.stdout.buffer.write(out[:10000])
sys.stderr.buffer.write(err[:3000])
print(f"\nInvocation {count}/6, exit {code}.", file=sys.stderr)
sys.exit(code)

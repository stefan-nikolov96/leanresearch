#!/usr/bin/env python3
"""Collect a common pre-search proposal before invoking the pilot runner."""
import json
import os
from pathlib import Path
import sys
import time

root = Path(__file__).resolve().parent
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
elif proposal.exists():
    os.execv(sys.executable, [sys.executable, str(root / "invoke"), *sys.argv[1:]])
else:
    sys.exit("Record the proposal with ./step plan first")

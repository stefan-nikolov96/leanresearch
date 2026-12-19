"""Stage fresh, matched workspaces and keep the assignment list outside them."""
import argparse
import json
from pathlib import Path
import shutil
import sys

import z3

from benchmarks.gauge.prepare import ROOT, prepare as stage_pilot

HERE = Path(__file__).resolve().parent
TOOLS = {
    "discovery": """from leanresearch.discovery import match
# Retrieve local hits with match("terms", cache="library", limit=5).
# Each match has .source_query, .version and .hit (formal_name, type, rank).""",
    "verification": """from leanresearch.verification import check
import z3
# check([Z3 premises], Z3 claim) checks consistency and seeks a counterexample.
# .status is proved, refuted, unknown or inconsistent. Inspect .witness as needed.""",
    "experiments": """from leanresearch.experiments import backtest
# backtest(series_dict, rules_dict, history=3, horizon=1, baseline="name", exact=True)
# Use integers or Fractions for exact observations and rule outputs.
# A rule takes a chronological tuple. Read .counts, .scores[name].mae and
# .scores[name].per_series. .best(tie_key=...) orders ties by transformed label.""",
}
ARMS = {
    "A": (),
    "B": (),
    "C1": ("discovery",),
    "C2": ("verification",),
    "C3": ("experiments",),
    "C": tuple(TOOLS),
}


def prepare(path, arm):
    modules = ARMS[arm]
    stage_pilot(path, "A" if arm == "A" else "B")
    # Exposing site-packages also exposes an installed leanresearch wheel to A and B.
    deps = path / ".dependencies"
    deps.mkdir()
    (deps / "z3").symlink_to(Path(z3.__file__).resolve().parent, target_is_directory=True)
    (path / ".deps").write_text(str(deps.resolve()))
    (path / "step").rename(path / "invoke")
    step = path / "step"
    step.write_text(f"#!{sys.executable}\n" + (HERE / "step.py").read_text().split("\n", 1)[1])
    step.chmod(0o755)
    brief = path / "brief.md"
    prompt = brief.read_text().replace(
        "All further work", "After the required ./step plan, all further work"
    )
    prompt += "\n" + (HERE / "evidence.md").read_text()
    if modules:
        package = path / "leanresearch"
        package.mkdir()
        (package / "__init__.py").touch()
        prompt += "\nUse these additional local tools for their respective steps.\n\n"
        for module in modules:
            shutil.copyfile(ROOT / "src/leanresearch" / f"{module}.py", package / f"{module}.py")
            prompt += TOOLS[module] + "\n\n"
    brief.write_text(prompt)


def stage(dest, blocks):
    if blocks < 1:
        raise ValueError("At least one block is required")
    dest.mkdir(parents=True, exist_ok=False)
    assignments = {}
    order = list(ARMS)
    for i in range(blocks):
        for arm in order:
            name = f"trial-{len(assignments)+1:03d}"
            assignments[name] = dict(block=i + 1, arm=arm)
            prepare(dest / name, arm)
        order = order[1:] + order[:1]
    (dest / "assignments.json").write_text(json.dumps(assignments, indent=2) + "\n")
    return assignments


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--blocks", type=int, default=1)
    args = parser.parse_args()
    for trial in stage(args.dest, args.blocks):
        print(args.dest / trial)

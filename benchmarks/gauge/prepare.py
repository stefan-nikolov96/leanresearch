"""Prepare matched A/B trials without exposing the evaluator or confirmation data."""
import argparse
import json
from pathlib import Path
import shutil
import sys

import z3

from leanresearch.discovery import offline as offline_required

from ..skills import skill_at
from .oracle import BASE

ROOT = BASE.parents[1]
# Keep this historical comparison independent of the current autonomous skill.
GAUGE_GUIDE = "3c4465d468733bda6e73fe3031fb8f26d561be0a"
CONDITIONS = {"A": "skill", "B": "reviewed"}


def prepare(path, arm, *, offline=False):
    """Stage a single trial, also used to replay a trusted submission."""
    if arm not in CONDITIONS:
        raise ValueError("Expected arm A or B")
    path = Path(path).resolve()
    path.mkdir(parents=True, exist_ok=False)
    for name in ("task.md", "development.json", "evidence.md"):
        shutil.copyfile(BASE / name, path / name)
    shutil.copytree(BASE / "library", path / "library")
    (path / "SKILL.md").write_bytes(skill_at(GAUGE_GUIDE))
    script = (BASE / "step.py").read_text().split("\n", 1)[1]
    (path / "step").write_text(f"#!{sys.executable}\n" + script)
    (path / "step").chmod(0o755)
    parts = [(path / name).read_text() for name in ("task.md", "evidence.md", "SKILL.md")]
    reference = ""
    if arm == "A":
        parts.append(
            "Skill-only trial. Apply the research principles with the supplied commands. "
            "The leanresearch Python package is unavailable in this trial."
        )
        # -S plus a single package keeps editable and wheel installs out of A.
        deps = path / ".dependencies"
        deps.mkdir()
        (deps / "z3").symlink_to(Path(z3.__file__).resolve().parent, target_is_directory=True)
    else:
        shutil.copytree(
            ROOT / "src/leanresearch",
            path / "leanresearch",
            ignore=shutil.ignore_patterns("__pycache__"),
        )
        # The introductory walkthrough contains the solution and holdout details.
        guide = (ROOT / "docs/reviewed.md").read_text()
        api = guide[guide.index("### Policy") : guide.index("## Stopping and recovery")]
        reviewed = (ROOT / "skills/leanresearch/reviewed.md").read_text()
        (path / "tools.md").write_text(api + "\n" + reviewed)
        parts.append((BASE / "tools.md").read_text())
        reference = ' You may also run "cat tools.md" for the full callback reference.'
    if offline or offline_required():
        discovery = "Offline practice. Only exact saved queries are available."
    else:
        (path / ".online").touch()
        discovery = (
            "Live Lean Finder is enabled. Cache misses send your question to a public service."
        )
    template = (BASE / "prompt.txt").read_text()
    intro = template.format(workspace=path, discovery=discovery, reference=reference)
    (path / "brief.md").write_text(intro + "\n" + "\n".join(parts))


def assignments(blocks):
    if blocks < 1:
        raise ValueError("At least one block is required")
    result = {}
    for block in range(1, blocks + 1):
        for arm in "AB" if block % 2 else "BA":
            result[f"trial-{len(result)+1:03d}"] = dict(block=block, arm=arm)
    return result


def read_assignments(root):
    """Require the treatment names too, since earlier studies reused letters."""
    manifest = json.loads((root / "assignments.json").read_text())
    trials = manifest.get("trials") if isinstance(manifest, dict) else None
    if (
        not isinstance(trials, dict)
        or type(manifest.get("offline", True)) is not bool
        or manifest.get("conditions") != CONDITIONS
        or len(trials) < 2
        or trials != assignments(len(trials) // 2)
    ):
        raise ValueError("Expected complete skill vs reviewed A/B blocks")
    return trials


def stage(dest, blocks, *, offline=False):
    offline = offline or offline_required()
    trials = assignments(blocks)
    dest.mkdir(parents=True, exist_ok=False)
    for name, metadata in trials.items():
        prepare(dest / name, metadata["arm"], offline=offline)
    manifest = dict(conditions=CONDITIONS, trials=trials, offline=offline)
    (dest / "assignments.json").write_text(json.dumps(manifest, indent=2) + "\n")
    return trials


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--blocks", type=int, default=1)
    parser.add_argument("--offline", action="store_true", help="Use only the frozen library")
    args = parser.parse_args()
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langgraph.graph import StateGraph
    except ImportError:
        parser.error(
            "Staging B requires the optional dependencies. Install with pip install -e '.[langgraph]'"
        )
    for trial in stage(args.dest, args.blocks, offline=args.offline):
        print(args.dest.resolve() / trial)

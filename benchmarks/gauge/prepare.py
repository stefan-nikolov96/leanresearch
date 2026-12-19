"""Prepare blinded, separate workspaces, omitting the evaluator and unseen data."""
import argparse
from pathlib import Path
import shutil
import sys

import z3

BASE = Path(__file__).resolve().parent
ROOT = BASE.parents[1]


def prepare(path, arm):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=False)
    for name in ("task.md", "development.json"):
        shutil.copyfile(BASE / name, path / name)
    shutil.copytree(BASE / "library", path / "library")
    (path / ".deps").write_text(str(Path(z3.__file__).resolve().parents[1]))
    script = (BASE / "step.py").read_text().split("\n", 1)[1]
    (path / "step").write_text(f"#!{sys.executable}\n" + script)
    (path / "step").chmod(0o755)
    if arm in ("B", "C"):
        shutil.copyfile(ROOT / "skills/leanresearch/SKILL.md", path / "SKILL.md")
    if arm == "C":
        shutil.copyfile(BASE / "tools.md", path / "tools.md")
        shutil.copytree(
            ROOT / "src/leanresearch",
            path / "leanresearch",
            ignore=shutil.ignore_patterns("__pycache__"),
        )

    files = ("task.md", "SKILL.md", "tools.md")
    intro = (BASE / "prompt.txt").read_text().format(workspace=path)
    (path / "brief.md").write_text(
        intro + "\n" + "\n".join((path / f).read_text() for f in files if (path / f).exists())
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--repeats", type=int, default=5)
    args = parser.parse_args()
    for i in range(args.repeats):
        order = "ABC"[i % 3 :] + "ABC"[: i % 3]
        for arm in order:
            path = args.dest / f"{arm}{i+1}"
            prepare(path, arm)
            print(path)

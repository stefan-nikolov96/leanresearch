"""Stage the two skill assignments for a host with separate participant environments."""

import argparse
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
SKILL = Path("skills/leanresearch")
CONTROL = "0bd3f20984788e106b78193c32212947aee5cd89"


def skill_at(commit):
    """Read the exact prompt from a full clone. Never substitute the live guide."""
    try:
        return subprocess.check_output(
            ["git", "show", f"{commit}:{SKILL}/SKILL.md"], cwd=ROOT, stderr=subprocess.PIPE
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise RuntimeError(f"Staging requires a Git clone containing {commit}") from exc


def stage(destination):
    baseline = skill_at(CONTROL)
    destination = Path(destination)
    destination.mkdir(parents=True, exist_ok=False)
    a, b = destination / "A", destination / "B"
    a.mkdir()
    b.mkdir()
    (a / "SKILL.md").write_bytes(baseline)
    (a / "assignment.md").write_text(
        "Use SKILL.md in skill-only mode (A). The benchmark brief takes precedence. "
        "Use the supplied Python, Z3 and public mathematics search channel. "
        "The toolkit and managed workflow are unavailable.\n"
    )
    shutil.copyfile(ROOT / SKILL / "SKILL.md", b / "SKILL.md")
    (b / "references").mkdir()
    for guide in (ROOT / SKILL / "references").glob("*.md"):
        shutil.copyfile(guide, b / "references" / guide.name)
    (b / "assignment.md").write_text(
        "Use SKILL.md and its references on demand. The benchmark brief takes precedence. "
        "Use the supplied Python, Z3 and public mathematics search channel. "
        "Choose any useful direct leanresearch tools within the brief.\n"
    )
    manifest = {
        "conditions": {"A": "skill", "B": "autonomous"},
        "control_commit": CONTROL,
        "checkout_commit": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip(),
        "sha256": {
            str(p.relative_to(destination)): sha256(p.read_bytes()).hexdigest()
            for p in sorted(destination.rglob("*"))
            if p.is_file()
        },
    }
    (destination / "assignments.json").write_text(json.dumps(manifest, indent=2) + "\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path)
    stage(parser.parse_args().destination)

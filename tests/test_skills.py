"""Assignment boundaries for the skill comparison."""
import hashlib
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory
import unittest

from benchmarks.skills import stage


class SkillComparison(unittest.TestCase):
    def test_control_is_the_original_skill_and_only_b_gets_current_references(self):
        with TemporaryDirectory() as tmp:
            directory = Path(tmp) / "pair"
            stage(directory)
            a, b = directory / "A", directory / "B"
            self.assertEqual({p.name for p in a.iterdir()}, {"SKILL.md", "assignment.md"})
            self.assertIn("skill-only", (a / "assignment.md").read_text())
            self.assertEqual(
                hashlib.sha256((a / "SKILL.md").read_bytes()).hexdigest(),
                "f6871f61025991a4cd18db2c361e985c588f0c8e3d7f4b480ab8ec3771aa8b79",
            )
            source = Path(__file__).resolve().parents[1] / "skills/leanresearch"
            self.assertEqual((b / "SKILL.md").read_bytes(), (source / "SKILL.md").read_bytes())
            self.assertFalse((b / "reviewed.md").exists())
            links = re.findall(r"\]\((references/[^)]+)\)", (b / "SKILL.md").read_text())
            self.assertTrue(links)
            for link in links:
                self.assertEqual((b / link).read_bytes(), (source / link).read_bytes())
            manifest = json.loads((directory / "assignments.json").read_text())
            self.assertEqual(manifest["conditions"], {"A": "skill", "B": "autonomous"})
            self.assertRegex(manifest["checkout_commit"], "^[a-f0-9]{40}$")
            for name, digest in manifest["sha256"].items():
                self.assertEqual(
                    hashlib.sha256((directory / name).read_bytes()).hexdigest(), digest
                )
            self.assertIn("A/SKILL.md", manifest["sha256"])
            self.assertIn("B/SKILL.md", manifest["sha256"])
            with self.assertRaises(FileExistsError):
                stage(directory)

"""The managed CLI uses the same home in different repositories."""
from contextlib import redirect_stdout, redirect_stderr
from importlib.util import find_spec
import io
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from leanresearch.__main__ import main
from leanresearch import discovery
from tests.test_discovery import HIT, response


class DataRootTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = Path(tmp.name)
        env = patch.dict(os.environ, XDG_CONFIG_HOME=str(base / "cfg"), LEANRESEARCH_OFFLINE="0")
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("LEANRESEARCH_HOME", None)
        self.addCleanup(os.chdir, Path.cwd())
        os.chdir(base)
        self.root = base / "data"

    def cli(self, *args, body=""):
        with patch("sys.argv", ["leanresearch", *map(str, args)]), patch(
            "sys.stdin", io.StringIO(body)
        ), redirect_stdout(io.StringIO()) as out:
            main()
        return json.loads(out.getvalue())

    def test_precedence_and_no_silent_fallback(self):
        self.assertEqual(self.cli("home")["root"], str(Path.cwd() / ".leanresearch"))
        self.cli("configure", self.root)
        self.assertEqual(self.cli("home")["root"], str(self.root))
        self.assertEqual(self.cli("project", "check"), {})
        alt = self.root.parent / "other"
        with patch.dict(os.environ, LEANRESEARCH_HOME=str(alt)):
            self.assertEqual(self.cli("home")["root"], str(alt))
            self.assertEqual(self.cli("--root", self.root, "home")["root"], str(self.root))
        self.root.rename(alt)
        with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit):
            self.cli("project", "list")
        self.assertIn("unavailable", err.getvalue())
        self.assertFalse(self.root.exists())

    def test_projects_and_snapshot_follow_home_from_another_repository(self):
        self.cli("configure", self.root)
        self.cli("project", "init", "lake", "--title", "Lake")
        source = Path("source.csv")
        source.write_text("6\n")
        self.cli("project", "snapshot", "lake", "frozen", source, "--source", "meter")
        source.write_text("7\n")
        Path("other").mkdir()
        os.chdir("other")
        self.assertIn("lake", self.cli("project", "check"))
        self.assertEqual((self.root / "projects/lake/datasets/frozen/input").read_text(), "6\n")
        self.assertFalse(Path(".leanresearch").exists())

    @patch("leanresearch.discovery.urlopen")
    def test_local_replay_pinned_even_after_shared_cache_refresh(self, get):
        self.cli("configure", self.root)
        get.side_effect = [response(HIT), response()]
        discovery.search("public")
        archive = self.root / "one" / "library"
        library = self.root / "library"
        first = discovery.managed_search("public", library=library, archive=archive, online=False)
        self.assertEqual(first.hits[0].formal_name, "abs_mul")
        self.cli("search", "public", "--refresh")
        self.assertEqual(discovery.match("abs_mul"), [])
        self.assertEqual(
            discovery.managed_search("public", library=library, archive=archive), first
        )
        self.assertEqual(get.call_count, 2)

    @unittest.skipUnless(
        find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"), "needs optional graph"
    )
    def test_external_agent_saves_decision_and_feedback(self):
        self.cli("configure", self.root)
        start = self.cli("start", "geo", "first", "--prompt", "Why is the curve flat?")
        p = start["pending"]
        self.assertEqual(p, self.cli("pending", "geo", "first")["pending"])
        reply = {
            "facts": {"curve": "The curve has three samples."},
            "brief": {
                "objective": "Explain the flat curve.",
                "constraints": "Use those samples.",
                "sources": {"objective": "prompt", "constraints": "facts.curve"},
            },
        }
        saved = self.cli("submit", "geo", "first", p["id"], body=json.dumps(reply))
        self.assertEqual(saved["pending"]["phase"], "structure")
        self.assertTrue(Path(start["results"]).is_dir())
        self.cli("feedback", "geo", "first", "--useful", "yes", "--note", "The framing helped.")
        self.assertEqual(len(self.cli("summary", "geo")["investigations"]), 1)
        self.assertEqual(self.cli("pending", "geo", "first")["pending"], saved["pending"])
        self.assertIn("geo", self.cli("project", "check"))

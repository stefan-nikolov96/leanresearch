import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from leanresearch.__main__ import main


class ProjectCLI(unittest.TestCase):
    def test_solution_failure_has_no_export(self):
        command = ["leanresearch", "solution", "study.db", "practice"]
        for outcome, message in [
            (None, "No confirmed solution"),
            (ImportError("Install LangGraph"), "Install LangGraph"),
        ]:
            with (
                self.subTest(message=message),
                patch("sys.argv", command),
                patch("leanresearch.checkpoints.solution", side_effect=[outcome]),
                redirect_stdout(io.StringIO()) as out,
                redirect_stderr(io.StringIO()) as err,
            ):
                with self.assertRaises(SystemExit) as exc:
                    main()
                self.assertEqual(exc.exception.code, 2)
                self.assertIn(message, err.getvalue())
                self.assertFalse(out.getvalue())

    def test_register_and_check_an_existing_investigation(self):
        with TemporaryDirectory() as tmp:
            root = Path(tmp) / "projects"
            work = Path(tmp) / "existing"
            work.mkdir()
            sample = work / "observations.csv"
            sample.write_text("value\n3\n")

            def invoke(*args):
                command = ["leanresearch", "project", "--root", str(root), *args]
                with patch("sys.argv", command), redirect_stdout(io.StringIO()) as out:
                    main()
                return json.loads(out.getvalue())

            created = invoke("init", "flow", "--title", "Flow forecasts")
            self.assertEqual(Path(created["path"]), root / "flow")
            invoke("dataset", "flow", "daily", str(sample), "--source", "Gauge")
            invoke(
                "problem",
                "flow",
                "forecast",
                "--objective",
                "Anticipate changes",
                "--constraints",
                "Use past data only",
                "--acceptance",
                "Lower forecast error",
                "--metric",
                "MAE",
                "--baseline",
                "persistence",
            )
            invoke(
                "investigate",
                "flow",
                "trend",
                "--problem",
                "forecast",
                "--question",
                "Is there a trend?",
                "--dataset",
                "daily",
                "--link",
                str(work),
            )
            self.assertIn("flow", invoke("list"))
            details = invoke("show", "flow", "trend")
            self.assertEqual(details["investigations"]["trend"]["datasets"], ["daily"])
            self.assertEqual(details["investigations"]["trend"]["problem"], "forecast")
            self.assertEqual(details["problems"]["forecast"]["metric"], "MAE")
            self.assertEqual(details["problems"]["forecast"]["baseline"], "persistence")
            self.assertEqual(invoke("check", "flow")["flow"]["problems"], ["forecast"])
            sample.write_text("value\n9\n")
            with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as exc:
                invoke("check")
            self.assertEqual(exc.exception.code, 2)
            self.assertIn("daily", err.getvalue())

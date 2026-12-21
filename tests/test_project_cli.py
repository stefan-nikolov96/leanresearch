import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from leanresearch.__main__ import main


class ProjectCLI(unittest.TestCase):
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
            self.assertIn("flow", invoke("check", "flow"))
            record = root / "flow/investigations/trend/investigation.json"
            row = json.loads(record.read_text())
            row["artifacts"]["analysis"] = "bound.txt"
            (work / "bound.txt").write_text("The correction vanishes on a constant series.")
            record.write_text(json.dumps(row))
            brief = Path(tmp) / "brief.json"
            brief.write_text(
                json.dumps(
                    dict(
                        approach="Test a trend correction.",
                        representation="Add half the most recent change.",
                        assumptions="Even spacing.",
                        validation="Recovers persistence for constant series.",
                        limitations="No accuracy estimate yet.",
                        implementation="Compute the change from the last two observations.",
                        acceptance_tests="Test against persistence on matched origins.",
                        evidence=["analysis"],
                    )
                )
            )
            invoke("propose", "flow", "trend", "linear", str(brief))
            packet = invoke("handoff", "flow", "trend", "linear")
            self.assertEqual(packet["problem_id"], "forecast")
            self.assertEqual(packet["solution"], json.loads(brief.read_text()))
            self.assertEqual(packet["basis"], "host")
            sample.write_text("value\n9\n")
            with redirect_stderr(io.StringIO()) as err, self.assertRaises(SystemExit) as exc:
                invoke("check")
            self.assertEqual(exc.exception.code, 2)
            self.assertIn("daily", err.getvalue())

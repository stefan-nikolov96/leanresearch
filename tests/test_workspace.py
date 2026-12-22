"""Exercise managed B runs against the real catalog and checkpoint store."""

from concurrent.futures import ThreadPoolExecutor
from importlib.util import find_spec
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

from leanresearch.journal import Journal
from leanresearch.projects import Project
from leanresearch.workspace import Workspace
from tests.framing_cases import DECISION, FACTS
from tests.reviewed_cases import PROBLEM, approve, audit, measure, policy
from tests.search_cases import QUESTION


@unittest.skipUnless(
    find_spec("langgraph") and find_spec("langgraph.checkpoint.sqlite"),
    "install leanresearch[langgraph]",
)
class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.project = Project(self.root / "projects", "weather")
        self.work = self.project.path / "investigations" / "changes" / "work"

    def open(self, **kwargs):
        return Workspace(self.root).open("weather", "changes", **kwargs)

    def investigation(self):
        return self.project.describe("changes", check=True)["investigations"]["changes"]

    def test_external_handoff_reopens_without_repeating_the_request(self):
        run = self.open(prompt="Explain the trace")
        first = run.start()["pending"]
        self.assertEqual(self.open().pending(), first)
        with self.assertRaises((ValueError, FileExistsError)):
            run.start()
        with self.assertRaises((ValueError, FileNotFoundError)):
            self.open(run_id="missing").resume()
        result = self.open().submit(first["id"], dict(facts=FACTS, clarify=DECISION))
        self.assertEqual(result["pending"]["role"], "user")
        with self.assertRaisesRegex(ValueError, "Stale"):
            self.open().submit(first["id"], {})
        self.assertEqual(self.open().resume(), result)
        self.assertEqual(run.path, self.work / "runs" / "main")
        self.assertTrue((self.work / "results").is_dir())
        self.assertEqual(json.loads((run.path / "result.json").read_text()), result)
        self.assertEqual(
            self.investigation()["runs"],
            {
                "main": dict(
                    record="runs/main/record.json", journal="runs/main/study.sqlite", run_id="main"
                )
            },
        )
        self.assertEqual(len(Journal(run.path / "study.sqlite").entries("main")), 2)

    def test_registration_precedes_execution_and_callbacks_survive_interruption(self):
        recorded = []

        def experiment(lag):
            record = self.investigation()["runs"]["main"]["record"]
            recorded.append(json.loads((self.work / record).read_text()))
            return {"error": 2}

        confirm = Mock(return_value={"accept": True})
        options = dict(
            tools=dict(experiment=experiment, measure=measure),
            policy=policy,
            screen=approve,
            audit=audit,
            confirm=confirm,
        )
        run = self.open(problem=PROBLEM, **options)
        replace = Path.replace

        def lose_result(temp, target):
            if target == run.path / "result.json":
                raise OSError("disk full")
            return replace(temp, target)

        with patch.object(Path, "replace", lose_result), self.assertRaisesRegex(
            OSError, "disk full"
        ):
            run.start()
        self.assertEqual([row["status"] for row in recorded], ["running"])
        result = self.open(**options).resume()
        self.assertEqual(result["status"], "recommended")
        self.assertEqual(json.loads((run.path / "result.json").read_text()), result)
        record = json.loads((run.path / "record.json").read_text())
        self.assertEqual(record["nomination"], "reverse")
        self.assertEqual(record["started_at"], recorded[0]["started_at"])
        self.assertEqual(self.open(**options).resume(), result)
        self.assertEqual(json.loads((run.path / "record.json").read_text()), record)
        self.assertEqual(len(recorded), 1)
        confirm.assert_called_once()
        self.assertEqual(len(self.investigation()["runs"]), 1)

    def test_interruption_before_first_checkpoint_is_recoverable(self):
        run = self.open(prompt="Explain the trace")
        with patch("leanresearch.graph._langgraph", side_effect=ImportError("missing graph")):
            with self.assertRaisesRegex(ImportError, "missing graph"):
                run.start()
        self.assertEqual(set(self.investigation()["runs"]["main"]), {"record"})
        self.assertEqual(
            json.loads((run.path / "record.json").read_text())["status"], "interrupted"
        )
        request = self.open().resume()["pending"]
        self.assertEqual(self.open().pending(), request)
        self.assertEqual(self.investigation()["runs"]["main"]["run_id"], "main")
        self.assertEqual(len(Journal(run.path / "study.sqlite").entries("main")), 1)

    def test_failed_decisions_remain_inspectable(self):
        run = self.open(prompt="Explain the trace", policy=Mock(side_effect=RuntimeError("busy")))
        result = run.start()
        self.assertEqual(result["status"], "failed")
        folder = self.work / self.investigation()["runs"]["main"]["record"]
        self.assertEqual(json.loads(folder.read_text())["status"], "failed")
        events = Journal(run.path / "study.sqlite").entries("main")
        self.assertIn("busy", events[1]["data"]["error"])

    def test_concurrent_runs_share_project_and_pinned_inputs(self):
        self.project.create("Local forecasts")
        data = self.root / "inputs"
        data.write_text("readings")
        self.project.dataset("spring", data, "Local readings")
        settings = dict(prompt="Explain the trace", datasets=["spring"])

        def start(run_id):
            return self.open(run_id=run_id, **settings).start()["pending"]["id"]

        with ThreadPoolExecutor(2) as pool:
            requests = list(pool.map(start, ["first", "second"]))
        self.assertNotEqual(*requests)
        self.assertEqual(self.project.describe()["title"], "Local forecasts")
        self.assertEqual(set(self.investigation()["runs"]), {"first", "second"})
        for change in (dict(prompt="Changed"), dict(datasets=[])):
            with self.subTest(change=change), self.assertRaises(ValueError):
                self.open(**(settings | change)).start()
        data.write_text("revised")
        with self.assertRaisesRegex(ValueError, "spring"):
            self.open(**settings).start()

    def test_rejects_linked_work_and_traversal(self):
        self.project.create("Local forecasts")
        external = self.root / "external"
        external.mkdir()
        self.project.investigate("changes", "Why?", work=external)
        with self.assertRaises(ValueError):
            self.open(prompt="Why?").start()
        self.assertEqual(list(external.iterdir()), [])
        for run_id in ("../x", "/tmp/bad", ""):
            with self.subTest(run_id=run_id), self.assertRaises(ValueError):
                self.open(run_id=run_id, prompt="Why?").start()

    def test_reopen_rejects_changed_question_and_linked_journal(self):
        run = self.open(prompt="Why?")
        run.start()
        manifest = self.work.parent / "investigation.json"
        original = manifest.read_text()
        manifest.write_text(original.replace("Why?", "A different question"))
        with self.assertRaises(ValueError):
            self.open().resume()
        manifest.write_text(original)
        database = run.path / "study.sqlite"
        alternate = database.rename(self.root / "elsewhere.sqlite")
        database.symlink_to(alternate)
        with self.assertRaises(ValueError):
            self.open().submit("unknown", {})

    def test_search_uses_private_archive_and_remembers_offline_setting(self):
        run = self.open(prompt="Explain the trace", search_online=False)
        request = run.start()["pending"]
        with patch("leanresearch.discovery.managed_search", side_effect=TimeoutError) as search:
            self.open().submit(request["id"], dict(facts=FACTS, search=QUESTION))
        search.assert_called_once_with(
            QUESTION["query"],
            library=self.root / "library",
            archive=run.path / "library",
            online=False,
        )

    def test_external_search_requires_the_trusted_tool_on_reopen(self):
        private = Mock(side_effect=TimeoutError)
        run = self.open(prompt="Explain the trace", tools={"search": private})
        request = run.start()["pending"]
        reply = dict(facts=FACTS, search=QUESTION)
        with patch("leanresearch.discovery.managed_search") as shared:
            with self.assertRaises(ValueError):
                self.open().submit(request["id"], reply)
            shared.assert_not_called()
        self.open(tools={"search": private}).submit(request["id"], reply)
        private.assert_called_once_with(QUESTION["query"])

    def test_submit_checks_pinned_inputs_before_advancing(self):
        self.project.create("Local forecasts")
        data = self.root / "sample"
        data.write_text("0")
        self.project.dataset("external", data, "One reading")
        snap = self.project.snapshot("own", data, "One reading", store=self.root / "datasets")
        run = self.open(prompt="Why?", datasets=["external", "own"])
        req = run.start()["pending"]
        for file in (data, (snap / "input").resolve()):
            self.assertEqual(self.open().pending(), req)
            file.chmod(0o600)
            file.write_text("1")
            file.chmod(0o400)
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.open().submit(req["id"], dict(facts=FACTS, clarify=DECISION))
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                self.open().resume()
            file.chmod(0o600)
            file.write_text("0")
            file.chmod(0o400)
        self.assertEqual(self.open().pending(), req)
        self.assertEqual(len(Journal(run.path / "study.sqlite").entries("main")), 1)

    def test_repeated_attempt_preserves_the_evaluation(self):
        tools = dict(experiment=Mock(), measure=measure)
        self.open(problem=PROBLEM, tools=tools).start()
        alternate = dict(PROBLEM, metric="MSE", acceptance="Lower MSE")
        with self.assertRaisesRegex(ValueError, "new investigation"):
            self.open(problem=alternate, run_id="extra", tools=tools).start()
        self.assertEqual(list(self.investigation()["runs"]), ["main"])

    def test_interrupted_registration_can_resume_before_dispatch(self):
        run = self.open(prompt="Explain the trace")
        replace = Path.replace

        def fail_manifest(temp, target):
            if target.name == "investigation.json":
                raise OSError("no space")
            return replace(temp, target)

        with patch.object(Path, "replace", fail_manifest), self.assertRaises(OSError):
            run.start()
        self.assertFalse((run.path / "study.sqlite").exists())
        pending = self.open().resume()["pending"]
        self.assertEqual(self.open().pending(), pending)
        self.assertEqual(list(self.investigation()["runs"]), ["main"])

    def test_interruption_before_first_checkpoint_preserves_trusted_host(self):
        opts = dict(
            tools=dict(experiment=Mock(), measure=measure),
            confirm=Mock(),
            screen=approve,
            audit=audit,
        )
        run = self.open(prompt="Explain the trace", **opts)
        with patch("leanresearch.graph._langgraph", side_effect=ImportError("missing graph")):
            with self.assertRaises(ImportError):
                run.start()
        with self.assertRaisesRegex(ValueError, "settings"):
            self.open().resume()
        req = self.open(**opts).resume()["pending"]
        self.assertEqual(self.open(**opts).pending(), req)

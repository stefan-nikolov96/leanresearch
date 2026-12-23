"""Host reviewed studies in a local project, independently of the caller's checkout."""

from contextlib import contextmanager, ExitStack
from datetime import datetime, timezone
import fcntl
from functools import partial
from importlib.metadata import PackageNotFoundError, version
import json
import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from . import discovery
from .config import data_root
from .projects import Project, _check_run, _directory, _id, _read
from .reviewed import Study


def _now():
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def _lock(folder, *, wait=True):
    """Lock a stable directory inode, since its manifests are atomically replaced."""
    fd = os.open(_directory(folder), os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
        yield
    finally:
        os.close(fd)


def _save(path, value):
    tmp = NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False)
    try:
        with tmp:
            json.dump(value, tmp, indent=2, ensure_ascii=False, allow_nan=False)
            tmp.write("\n")
        Path(tmp.name).replace(path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def _check_inputs(row, record):
    question = record["prompt"] or record["problem"]["objective"]
    if row["question"] != question or row["datasets"] != record["datasets"]:
        raise ValueError("Use a new investigation for different inputs")


def _recover(study):
    try:
        return study.resume()
    except ValueError:
        # A registered run may have stopped before its first checkpoint. Study.start()
        # independently rejects any existing checkpoint or evidence.
        return study.start()


class Workspace:
    """Open managed workflow B runs. Only start() creates a new run."""

    def __init__(self, root: Path | None = None):
        self.root = data_root(root)

    def open(
        self,
        project,
        investigation,
        *,
        prompt=None,
        problem=None,
        run_id="main",
        datasets=(),
        tools=None,
        **study_options,
    ):
        """Supply a prompt or Study problem to start. Reopen with the same trusted callbacks."""
        inputs = dict(prompt=prompt, problem=problem, datasets=list(datasets))
        return ManagedRun(self.root, project, investigation, run_id, inputs, tools, study_options)


class _RunFiles:
    """Shared identity, registration and single-writer rules for both kinds of run."""

    def __init__(self, root, project, investigation, run_id, inputs, tools, options):
        self._root = root
        self._project = Project(root / "projects", project)
        folder = self._project.path / "investigations" / _id(investigation)
        self._manifest = folder / "investigation.json"
        self.path = folder / "work" / "runs" / _id(run_id)
        self.results = folder / "work" / "results"
        self._record = self.path / "record.json"
        self._relative = f"runs/{run_id}/record.json"
        self._database = self.path / "study.sqlite"
        self._journal = dict(journal=f"runs/{run_id}/study.sqlite", run_id=run_id)
        self._identity = dict(
            workflow=self.workflow, project=project, investigation=investigation, run_id=run_id
        )
        self._inputs = inputs
        self._tools = dict(tools or {})
        self._options = options

    def _row(self):
        name = self._manifest.parent.name
        return self._project.describe(name)["investigations"][name]

    def _digests(self, record):
        return {key: self._project.check_dataset(key)["sha256"] for key in record["datasets"]}

    def _register(self, record):
        if not self._project.path.exists():
            self._project.create(record["project"])
        question = record["prompt"] or record["problem"]["objective"]
        if not self._manifest.parent.exists():
            self._project.investigate(record["investigation"], question, record["datasets"])
        else:
            row = self._row()
            if self.path.name in row["runs"]:
                raise FileExistsError("Run ID already exists. Resume or choose a new ID.")
            _check_inputs(row, record)
            for key, entry in row["runs"].items():
                if entry["record"] == f"runs/{key}/record.json":
                    original = _read(_directory(self.path.parent / key) / "record.json")
                    if (
                        original["problem"] != record["problem"]
                        or original["digests"] != record["digests"]
                    ):
                        raise ValueError(
                            "Use a new investigation for different inputs or acceptance rules"
                        )
        self.results.mkdir(exist_ok=True)
        self.path.mkdir(parents=True)
        _save(self._record, record)
        row = self._row()
        row["runs"][self.path.name] = dict(record=self._relative)
        _save(self._manifest, row)

    def _reopen(self, action):
        row = self._row()
        entry = row["runs"].get(self.path.name)
        # A crash can separate the two atomic writes made by _register.
        interrupted = (
            entry is None
            and action == "resume"
            and self._record.is_file()
            and list(self.path.iterdir()) == [self._record]
        )
        if not interrupted and (not entry or entry["record"] != self._relative):
            raise ValueError("Unknown managed run")
        record = _read(self._record)
        if any(record.get(k) != v for k, v in self._identity.items()):
            raise ValueError("Incompatible run record")
        if record["custom_search"] != ("search" in self._tools):
            raise ValueError("Reopen with the original search tool")
        _check_inputs(row, record)
        for key, value in self._inputs.items():
            if value is not None and value != [] and record[key] != value:
                raise ValueError("Incompatible run inputs")
        if interrupted:
            entry = row["runs"][self.path.name] = dict(record=self._relative)
            _save(self._manifest, row)
        if "journal" in entry and (
            not self._database.is_file() or not self._journal.items() <= entry.items()
        ):
            raise ValueError("Missing or incompatible study journal")
        return record, "journal" in entry

    def _link_journal(self):
        if not self._database.is_file():
            return
        try:
            _check_run(self._database, self.path.name)
        except ValueError:
            return  # A synchronous checkpoint can precede the first journal row.
        with _lock(self._root):
            row = self._row()
            row["runs"][self.path.name].update(self._journal)
            _save(self._manifest, row)

    @contextmanager
    def _active(self, action):
        if action in ("start", "open"):
            self._root.mkdir(mode=0o700, parents=True, exist_ok=True)
        for path in (self.path, self.results, self._root / "library", self.path / "library"):
            if path.resolve() != path:
                raise ValueError(f"Unexpected link in managed workspace: {path}")
        if any(file.is_symlink() for file in self.path.glob("study.sqlite*")):
            raise ValueError("Unexpected journal link")

        # Hold the catalog lock only for setup and manifest updates. Different
        # runs may execute concurrently, but each Study needs a single writer.
        with ExitStack() as locks:
            with _lock(self._root):
                if action == "open":
                    action = "resume" if self.path.exists() else "start"
                if action == "start":
                    if (self._inputs["prompt"] is None) == (self._inputs["problem"] is None):
                        raise ValueError("Supply either a prompt or a problem")
                    now = _now()
                    record = dict(
                        **self._identity,
                        **self._inputs,
                        status="running",
                        nomination=None,
                        started_at=now,
                        updated_at=now,
                        custom_search="search" in self._tools,
                        search_online=self._options.get("search_online", True),
                    )
                    study, record["settings"] = self._prepare(record)
                    try:
                        record["toolkit"] = version("leanresearch")
                    except PackageNotFoundError:
                        record["toolkit"] = None
                    record["digests"] = self._digests(record)
                    self._register(record)
                    linked = False
                else:
                    record, linked = self._reopen(action)
                    study, settings = self._prepare(record)
                    if record["settings"] != settings:
                        raise ValueError("Reopen with the original workflow settings")
                locks.enter_context(_lock(self.path, wait=False))
            if action in ("resume", "submit") and record["digests"] != self._digests(record):
                raise ValueError("Dataset snapshot changed since registration")
            yield study, record, linked


class ManagedRun(_RunFiles):
    workflow = "B"

    def _prepare(self, record):
        settings = {"search_online": record["search_online"], **self._options}
        tools = self._tools.copy()
        # A registered run keeps its original contract on recovery. A host that
        # explicitly owns confirmation can still evaluate a standalone study.
        if "settings" in record:
            settings["research_only"] = record["settings"].get("research_only", False)
        else:
            settings["research_only"] = "experiment" in tools and settings.get("confirm") is None
        tools.setdefault(
            "search",
            partial(
                discovery.managed_search,
                library=self._root / "library",
                archive=self.path / "library",
                online=settings["search_online"],
            ),
        )
        study = Study(
            self._database,
            self.path.name,
            prompt=record["prompt"],
            problem=record["problem"],
            tools=tools,
            **settings,
        )
        return study, study._spec

    def _execute(self, action, *args, **kwargs):
        with self._active(action) as (study, record, linked):
            if action in ("pending", "submit") and not self._database.is_file():
                raise ValueError("Resume the interrupted run first")
            if action == "pending":
                return study.pending()
            try:
                if action == "resume" and not linked:
                    result = _recover(study)
                else:
                    result = getattr(study, action)(*args, **kwargs)
                path = self.path / "result.json"
                if action == "resume" and record["status"] == result["status"]:
                    if path.is_file() and _read(path) == result:
                        return result
                _save(path, result)
                record.update(
                    status=result["status"], nomination=result["nomination"], updated_at=_now()
                )
                _save(self._record, record)
            except ValueError:
                # Stale replies and incompatible callers must leave the saved run alone.
                raise
            except (Exception, KeyboardInterrupt) as exc:
                record.update(status="interrupted", updated_at=_now())
                record.setdefault("interruptions", []).append(
                    dict(at=record["updated_at"], error=f"{type(exc).__name__}: {exc}")
                )
                _save(self._record, record)
                raise
            finally:
                if not linked:
                    self._link_journal()
            return result

    def start(self) -> dict:
        return self._execute("start")

    def pending(self) -> dict | None:
        return self._execute("pending")

    def resume(self) -> dict:
        return self._execute("resume")

    def submit(self, request_id: str, response: dict, *, execution_ms=None) -> dict:
        return self._execute("submit", request_id, response, execution_ms=execution_ms)

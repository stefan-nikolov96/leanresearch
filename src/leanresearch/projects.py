"""Local project manifests. Only the host opens the catalog or links a workspace."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3


def _id(name):
    if not isinstance(name, str) or not re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]*", name):
        raise ValueError(f"Invalid catalog ID {name!r}")
    return name


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"Expected nonempty {label}")
    return value


def _fields(row, required, optional=()):
    if not isinstance(row, dict):
        raise ValueError("Expected a JSON object")
    missing = set(required) - row.keys()
    extra = row.keys() - set(required) - set(optional)
    if missing or extra:
        raise ValueError(f"Check fields {sorted(missing | extra)}")


def _records(row, name):
    records = row[name]
    if not isinstance(records, dict):
        raise ValueError(f"Expected an object for {name}")
    for key, record in records.items():
        yield _id(key), record


def _digest(file):
    if not file.is_file():
        raise ValueError(f"Expected a regular file at {file}")
    digest = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _verify(file, expected, check):
    if not re.fullmatch("[0-9a-f]{64}", _text(expected, "sha256")):
        raise ValueError(f"Expected SHA-256 for {file}")
    if check and _digest(file) != expected:
        raise ValueError(f"SHA-256 mismatch for {file}")


def _read(path):
    if path.is_symlink():
        raise ValueError(f"Unexpected manifest link {path}")

    def unique(pairs):
        row = {}
        for key, value in pairs:
            if key in row:
                raise ValueError(f"Duplicate key {key!r} in {path}")
            row[key] = value
        return row

    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique)


def _write(path, data):
    with path.open("x", encoding="utf-8") as stream:
        json.dump(data, stream, indent=2, ensure_ascii=False, allow_nan=False)
        stream.write("\n")


def _directory(path):
    if path.is_symlink() or not path.is_dir():
        raise ValueError(f"Expected a catalog directory at {path}")
    return path


def _children(parent):
    return [
        p.name
        for p in sorted(_directory(parent).iterdir())
        if not p.name.startswith(".") and p.is_dir()
    ]


def _link(path, target):
    path.symlink_to(os.path.relpath(target, path.parent), target_is_directory=target.is_dir())


def _check_run(file, run_id, candidate=None):
    # Journal() initializes a database. Checking a reference must never do so.
    # A normal read-only connection can create -wal / -shm beside an archive.
    # An active WAL, on the other hand, can contain the very run we need to see.
    wal = file.with_name(file.name + "-wal")
    uri = file.as_uri() + "?mode=ro"
    if not wal.exists() or not wal.stat().st_size:
        uri += "&immutable=1"
    try:
        with closing(sqlite3.connect(uri, uri=True)) as db:
            if candidate is not None:
                events = db.execute(
                    "SELECT kind,data FROM evidence WHERE run=? ORDER BY id DESC LIMIT 3", (run_id,)
                ).fetchall()
                if events:
                    return _decision(events, candidate)
            elif db.execute("SELECT 1 FROM evidence WHERE run=? LIMIT 1", (run_id,)).fetchone():
                return
    except sqlite3.Error as exc:
        raise ValueError(f"Cannot read evidence in {file}: {exc}") from exc
    raise ValueError(f"Unknown run {run_id!r} in {file}")


def _decision(events, candidate):
    """Match the terminal journal records. Never export the confirmation payload."""
    confirmation = None
    if events[0][0] == "confirmation":
        confirmation = json.loads(events.pop(0)[1])
    if not events or events[0][0] != "selection":
        raise ValueError("Missing frozen selection")
    selection = json.loads(events[0][1])
    if (
        not isinstance(selection, dict)
        or selection.get("nomination") != candidate
        or selection.get("status") != "unconfirmed"
    ):
        raise ValueError("Candidate does not match the frozen nomination")
    if confirmation is None:
        return "unconfirmed"
    if not isinstance(confirmation, dict) or confirmation.get("accept") is not True:
        return "retained"
    if len(events) == 2 and events[1][0] == "audit":
        audit = json.loads(events[1][1])
        if (
            isinstance(audit, dict)
            and audit.get("stage") == "selection"
            and audit.get("proposal") == candidate
            and audit.get("next") == "freeze"
            and audit.get("error") is None
        ):
            return "confirmed"
    return "unaudited"


def _validate(row, known, work, check):
    _fields(row, ("question", "datasets", "runs", "artifacts", "findings"), ("problem",))
    _text(row["question"], "question")
    ids = row["datasets"]
    if (
        not isinstance(ids, list)
        or not all(_id(i) in known for i in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError(f"Expected distinct registered dataset IDs, got {ids!r}")
    if check:
        work = work.resolve(strict=True)
        if not work.is_dir():
            raise ValueError(f"Missing workspace {work}")

    def reference(value):
        relative = Path(_text(value, "relative file path"))
        if relative.is_absolute() or ".." in relative.parts or not relative.parts:
            raise ValueError(f"Invalid workspace path {value!r}")
        path = work / relative
        if check:
            path = path.resolve(strict=True)
            if not path.is_relative_to(work) or not path.is_file():
                raise ValueError(f"Expected a file inside {work}, got {value!r}")
        return path

    for _, path in _records(row, "artifacts"):
        reference(path)
    for _, run in _records(row, "runs"):
        _fields(run, ("record",), ("journal", "run_id", "experiments"))
        reference(run["record"])
        if "journal" in run or "run_id" in run:
            db = reference(run.get("journal"))
            name = _text(run.get("run_id"), "run_id")
            if check:
                _check_run(db, name)
        if "experiments" in run:
            for _, trial in _records(run, "experiments"):
                _fields(trial, ("program", "result", "sha256"))
                _verify(reference(trial["program"]), trial["sha256"], check)
                reference(trial["result"])
    for key, finding in _records(row, "findings"):
        _fields(finding, ("kind", "text", "evidence"), ("run",))
        if finding["kind"] not in ("observation", "result", "hypothesis", "question"):
            raise ValueError(f"Invalid kind for finding {key}")
        _text(finding["text"], "finding")
        if _id(finding["evidence"]) not in row["artifacts"]:
            raise ValueError(f"Unknown artifact for finding {key}")
        if "run" in finding and _id(finding["run"]) not in row["runs"]:
            raise ValueError(f"Unknown run for finding {key}")


def _problem(row):
    fields = ("objective", "constraints", "acceptance")
    _fields(row, fields)
    for key in fields:
        _text(row[key], key)
    return row


def _proposal(doc, investigation, work, check):
    """Validate host-authored content and references without grading scientific claims."""
    if "problem" not in investigation:
        raise ValueError("Link the investigation to a problem first")
    fields = (
        "approach",
        "representation",
        "assumptions",
        "validation",
        "limitations",
        "implementation",
        "acceptance_tests",
    )
    _fields(
        doc, (*fields, "evidence"), ("run", "experiment", "candidate", "alternatives", "guarantees")
    )
    for key in (*fields, "alternatives", "guarantees"):
        if key in doc:
            _text(doc[key], key)
    evidence = doc["evidence"]
    if (
        not isinstance(evidence, list)
        or not evidence
        or not all(_id(key) in investigation["artifacts"] for key in evidence)
        or len(set(evidence)) != len(evidence)
    ):
        raise ValueError("Cite one or more distinct investigation artifacts")
    runs = investigation["runs"]
    if runs and "run" not in doc:
        raise ValueError("Identify the source run")
    if "run" in doc and _id(doc["run"]) not in runs:
        raise ValueError("Unknown source run")
    run = runs.get(doc.get("run"), {})
    if "experiment" in doc and _id(doc["experiment"]) not in run.get("experiments", {}):
        raise ValueError("Unknown experiment in source run")
    if "journal" in run:
        candidate = _text(doc.get("candidate"), "candidate")
        if check:
            return _check_run(
                (work / run["journal"]).resolve(strict=True), run["run_id"], candidate
            )
    elif "candidate" in doc:
        raise ValueError("A workflow candidate needs a journal")
    else:
        return "host"


def _folders(parent):
    # Older manifests predate the optional problem and proposal collections.
    if not parent.exists() and not parent.is_symlink():
        return []
    return _children(parent)


def _create_record(parent, name, filename, row):
    folder = parent / _id(name)
    parent.mkdir(exist_ok=True)
    _directory(parent)
    folder.mkdir()
    _write(folder / filename, row)
    return folder


class Project:
    """Group dataset references and investigations without rewriting study files."""

    def __init__(self, root: Path, name: str):
        self.path = Path(root) / _id(name)

    def create(self, title: str) -> Path:
        _text(title, "project title")
        self.path.mkdir(parents=True)
        (self.path / "datasets").mkdir()
        (self.path / "investigations").mkdir()
        _write(self.path / "project.json", {"title": title})
        return self.path

    def _title(self):
        row = _read(_directory(self.path) / "project.json")
        _fields(row, ("title",))
        return _text(row["title"], "project title")

    def dataset(self, name: str, file: Path, source: str) -> Path:
        """Pin the bytes of a dataset or its existing split manifest."""
        self._title()
        folder = _directory(self.path / "datasets") / _id(name)
        file = Path(file).resolve(strict=True)
        row = dict(source=_text(source, "source"), sha256=_digest(file))
        folder.mkdir()
        _link(folder / "input", file)
        _write(folder / "dataset.json", row)
        return folder

    def _datasets(self, check):
        parent = self.path / "datasets"
        rows = {}
        for name in _children(parent):
            folder = _directory(parent / _id(name))
            row = _read(folder / "dataset.json")
            _fields(row, ("source", "sha256"))
            _text(row["source"], "source")
            _verify(folder / "input", row["sha256"], check)
            rows[name] = row
        return rows

    def problem(self, name, *, objective, constraints, acceptance):
        """Define the outcome shared by one or more research questions."""
        self._title()
        row = _problem(dict(objective=objective, constraints=constraints, acceptance=acceptance))
        return _create_record(self.path / "problems", name, "problem.json", row)

    def _problems(self):
        parent = self.path / "problems"
        return {
            key: _problem(_read(_directory(parent / _id(key)) / "problem.json"))
            for key in _folders(parent)
        }

    def investigate(
        self,
        name: str,
        question: str,
        datasets=(),
        work: Path | None = None,
        *,
        problem=None,
        runs=None,
        artifacts=None,
        findings=None,
    ) -> Path:
        """Start empty or register completed work. Existing destinations are never reused."""
        self._title()
        folder = _directory(self.path / "investigations") / _id(name)
        row = dict(
            question=question,
            datasets=list(datasets),
            runs={} if runs is None else runs,
            artifacts={} if artifacts is None else artifacts,
            findings={} if findings is None else findings,
        )
        if problem is not None:
            if _id(problem) not in self._problems():
                raise ValueError(f"Unknown problem {problem!r}")
            row["problem"] = problem
        if work is None and (row["runs"] or row["artifacts"]):
            raise ValueError("Existing files require a workspace")
        target = Path(work).resolve(strict=True) if work is not None else folder / "work"
        if work is not None and folder.resolve().is_relative_to(target):
            raise ValueError("A workspace cannot contain its own catalog entry")
        known = self._datasets(False)
        _validate(row, known, target, work is not None)
        for key in row["datasets"]:
            _verify(self.path / "datasets" / key / "input", known[key]["sha256"], True)
        folder.mkdir()
        if work is None:
            target.mkdir()
        else:
            _link(folder / "work", target)
        _write(folder / "investigation.json", row)
        return folder

    def propose(self, investigation, name, document):
        """Save an explicit solution proposal. A draft can precede confirmation."""
        data = self.describe(investigation, check=True)
        folder = self.path / "investigations" / investigation
        _proposal(document, data["investigations"][investigation], folder / "work", True)
        return _create_record(folder / "proposals", name, "proposal.json", document)

    def handoff(self, investigation, name):
        """Project one checked proposal for supervised implementation."""
        data = self.describe(investigation, check=True)
        row = data["investigations"][investigation]
        if _id(name) not in row["proposals"]:
            raise ValueError(f"Unknown solution proposal {name!r}")
        doc = row["proposals"][name]
        work = self.path / "investigations" / investigation / "work"
        basis = _proposal(doc, row, work, True)
        if basis not in ("host", "confirmed"):
            raise ValueError(f"Independent confirmation required for handoff ({basis})")
        problem = row["problem"]
        packet = dict(
            project=self.path.name,
            problem_id=problem,
            problem=data["problems"][problem],
            investigation=investigation,
            question=row["question"],
            proposal=name,
            solution=doc,
            basis=basis,
            datasets=row["datasets"],
            evidence={key: row["artifacts"][key] for key in doc["evidence"]},
        )
        if "experiment" in doc:
            packet["experiment"] = row["runs"][doc["run"]]["experiments"][doc["experiment"]]
        return packet

    def describe(self, investigation: str | None = None, *, check=False) -> dict:
        title = self._title()
        problems = self._problems()
        datasets = self._datasets(check and investigation is None)
        parent = _directory(self.path / "investigations")
        rows = {}
        for name in _children(parent) if investigation is None else [investigation]:
            folder = _directory(parent / _id(name))
            row = _read(folder / "investigation.json")
            try:
                _validate(row, datasets, folder / "work", check)
                if "problem" in row and _id(row["problem"]) not in problems:
                    raise ValueError(f"Unknown problem {row['problem']!r}")
                if check and investigation is not None:
                    for key in row["datasets"]:
                        _verify(
                            self.path / "datasets" / key / "input", datasets[key]["sha256"], True
                        )
                row["proposals"] = {}
                proposals = folder / "proposals"
                for key in _folders(proposals):
                    doc = _read(_directory(proposals / _id(key)) / "proposal.json")
                    _proposal(doc, row, folder / "work", check)
                    row["proposals"][key] = doc
            except ValueError as exc:
                raise ValueError(f"{folder}: {exc}") from exc
            rows[name] = row
        return dict(title=title, problems=problems, datasets=datasets, investigations=rows)


def catalog(root: Path, project: str | None = None, *, check=False) -> dict:
    """Derive a cross-run index from manifests. Listing never opens study data."""
    root = Path(root)
    if project is None and not check and not root.exists():
        return {}
    index = {}
    for name in _children(root) if project is None else [project]:
        data = Project(root, name).describe(check=check)
        for row in data["investigations"].values():
            row["experiments"] = sum(len(r.get("experiments", {})) for r in row["runs"].values())
            for key in ("runs", "artifacts", "findings", "proposals"):
                row[key] = list(row[key])
        data["problems"] = list(data["problems"])
        data["datasets"] = list(data["datasets"])
        index[name] = data
    return index

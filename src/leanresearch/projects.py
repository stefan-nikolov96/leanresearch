"""Local project manifests. Only the host opens the catalog or links a workspace."""

from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
from tempfile import NamedTemporaryFile, TemporaryDirectory

from .requirements import validate_problem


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


def _digest(file, copy=None):
    if not file.is_file():
        raise ValueError(f"Expected a regular file at {file}")
    digest = hashlib.sha256()
    with file.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
            if copy is not None:
                copy.write(chunk)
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


def _files(folder):
    for path in sorted(_directory(folder).iterdir()):
        if path.is_symlink() or not path.is_dir():
            yield path
        else:
            yield from _files(path)


def _tree_digest(files):
    manifest = json.dumps(files, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(manifest.encode()).hexdigest()


def _check_blob(blob, digest):
    if blob.is_symlink():
        raise ValueError(f"Unexpected link in dataset store at {blob}")
    _verify(blob, digest, True)
    if blob.stat().st_mode & 0o222:
        raise ValueError(f"Expected a read-only dataset at {blob}")


def _store(file, store, link):
    if file.is_symlink():
        raise ValueError(f"Unexpected link in dataset at {file}")
    # Publish only complete copies. Concurrent imports can share the winner's bytes.
    with NamedTemporaryFile(dir=store) as tmp:
        digest = _digest(file, tmp)
        tmp.flush()
        os.fchmod(tmp.fileno(), 0o400)
        blob = store / digest
        try:
            os.link(tmp.name, blob)
        except FileExistsError:
            _check_blob(blob, digest)
            if file.samefile(blob):
                raise ValueError(f"Dataset store aliases its source at {file}")
    link.parent.mkdir(parents=True, exist_ok=True)
    _link(link, blob)
    return digest


def _check_snapshot(path, row, store, check):
    if row.get("managed") is not True:
        raise ValueError(f"Invalid managed snapshot at {path}")
    if "files" in row:
        files = row["files"]
        if not isinstance(files, dict) or not files or _tree_digest(files) != row["sha256"]:
            raise ValueError(f"Invalid snapshot manifest at {path}")
        if check and {p.relative_to(path).as_posix() for p in _files(path)} != files.keys():
            raise ValueError(f"Changed snapshot contents at {path}")
    else:
        files = {"": row["sha256"]}
    if check:
        _directory(store)
    for name, digest in files.items():
        link = path / name
        _verify(link, digest, False)
        if check:
            blob = store / digest
            if not link.is_symlink() or os.readlink(link) != os.path.relpath(blob, link.parent):
                raise ValueError(f"Invalid snapshot link at {link}")
            _check_blob(blob, digest)


def _open_journal(file):
    # Journal() initializes a database. Checking a reference must never do so.
    # A normal read-only connection can create -wal / -shm beside an archive.
    # An active WAL, on the other hand, can contain the very run we need to see.
    wal = file.with_name(file.name + "-wal")
    uri = file.as_uri() + "?mode=ro"
    if not wal.exists() or not wal.stat().st_size:
        uri += "&immutable=1"
    return closing(sqlite3.connect(uri, uri=True))


def _check_run(file, run_id):
    try:
        with _open_journal(file) as db:
            if db.execute("SELECT 1 FROM evidence WHERE run=? LIMIT 1", (run_id,)).fetchone():
                return
    except sqlite3.Error as exc:
        raise ValueError(f"Cannot read evidence in {file}: {exc}") from exc
    raise ValueError(f"Unknown run {run_id!r} in {file}")


def _checked_file(work, relative):
    """Resolve a registered file inside an already resolved work directory."""
    path = (work / relative).resolve(strict=True)
    if not path.is_relative_to(work) or not path.is_file():
        raise ValueError(f"Expected a file inside {work}, got {str(relative)!r}")
    return path


def _validate(row, known, problems, work, check):
    _fields(row, ("question", "datasets", "runs", "artifacts", "findings"), ("problem",))
    _text(row["question"], "question")
    if "problem" in row and _id(row["problem"]) not in problems:
        raise ValueError(f"Unknown problem {row['problem']!r}")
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
        return _checked_file(work, relative) if check else work / relative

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

    def snapshot(self, name: str, file: Path, source: str, *, store: Path) -> Path:
        """Copy a file or a directory of inputs into the store beside the catalog."""
        self._title()
        folder = _directory(self.path / "datasets") / _id(name)
        if folder.exists() or folder.is_symlink():
            raise FileExistsError(folder)
        store = Path(store)
        if store.absolute() != _directory(self.path.parent).parent.absolute() / "datasets":
            raise ValueError("Expected a datasets store beside the projects catalog")
        file = Path(file)
        row = dict(source=_text(source, "source"), managed=True)
        if file.is_dir() and any(
            p.resolve().is_relative_to(file.resolve()) for p in (folder, store)
        ):
            raise ValueError("A snapshot cannot contain its store or catalog entry")
        store.mkdir(exist_ok=True)
        _directory(store)
        with TemporaryDirectory(dir=folder.parent, prefix=".") as tmp:
            target = Path(tmp) / "input"
            if file.is_dir():
                files = {}
                for item in _files(file):
                    key = item.relative_to(file).as_posix()
                    files[key] = _store(item, store, target / key)
                if not files:
                    raise ValueError(f"No files in {file}")
                row.update(files=files, sha256=_tree_digest(files))
            else:
                row["sha256"] = _store(file, store, target)
            _write(Path(tmp) / "dataset.json", row)
            Path(tmp).rename(folder)
        return folder

    def _dataset(self, name, check):
        folder = _directory(_directory(self.path / "datasets") / _id(name))
        row = _read(folder / "dataset.json")
        _fields(row, ("source", "sha256"), ("managed", "files"))
        _text(row["source"], "source")
        if "managed" in row or "files" in row:
            store = _directory(self.path.parent).parent / "datasets"
            _check_snapshot(folder / "input", row, store, check)
        else:
            _verify(folder / "input", row["sha256"], check)
        return row

    def check_dataset(self, name: str) -> dict:
        """Verify one registered input before using it again."""
        self._title()
        return self._dataset(name, True)

    def _datasets(self, check):
        return {name: self._dataset(name, check) for name in _children(self.path / "datasets")}

    def problem(self, name: str, **problem) -> Path:
        """Register a shared problem. Specify an empirical test or a direct evidence type to run it."""
        self._title()
        folder = self.path / "problems" / _id(name)
        validate_problem(problem)
        folder.parent.mkdir(exist_ok=True)
        _directory(folder.parent)
        folder.mkdir()
        _write(folder / "problem.json", problem)
        return folder

    def _problems(self):
        parent = self.path / "problems"
        if not parent.exists() and not parent.is_symlink():
            return {}
        return {
            key: validate_problem(_read(_directory(parent / _id(key)) / "problem.json"))
            for key in _children(parent)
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
            row["problem"] = problem
        if work is None and (row["runs"] or row["artifacts"]):
            raise ValueError("Existing files require a workspace")
        target = Path(work).resolve(strict=True) if work is not None else folder / "work"
        if work is not None and folder.resolve().is_relative_to(target):
            raise ValueError("A workspace cannot contain its own catalog entry")
        known = self._datasets(False)
        _validate(row, known, self._problems(), target, work is not None)
        for key in row["datasets"]:
            self._dataset(key, True)
        folder.mkdir()
        if work is None:
            target.mkdir()
        else:
            _link(folder / "work", target)
        _write(folder / "investigation.json", row)
        return folder

    def describe(self, investigation: str | None = None, *, check=False) -> dict:
        title = self._title()
        problems = self._problems()
        datasets = self._datasets(check)
        parent = _directory(self.path / "investigations")
        rows = {}
        for name in _children(parent) if investigation is None else [investigation]:
            folder = _directory(parent / _id(name))
            row = _read(folder / "investigation.json")
            try:
                _validate(row, datasets, problems, folder / "work", check)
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
            for key in ("runs", "artifacts", "findings"):
                row[key] = list(row[key])
        data["problems"] = list(data["problems"])
        data["datasets"] = list(data["datasets"])
        index[name] = data
    return index

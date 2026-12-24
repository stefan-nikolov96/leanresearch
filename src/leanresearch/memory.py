"""Search registered local evidence. Curation is explicit and pins its sources."""

from collections import Counter
from functools import cache
from hashlib import sha256
from math import log1p
import re
import sqlite3

from .config import data_root
from .discovery import _tokens
from .evidence import _with_sources
from .journal import _evidence_json, read_entries
from .projects import Project, _check_run, _checked_file, _children, _open_journal, _read, _text
from .research import Research
from .workspace import _lock, _save


def _evidence(root, project, investigation, run_id):
    # Validate registration and dataset snapshots without resuming or repairing a journal.
    study = Research(root, project, investigation, run_id, {}, {}, {})
    if not study._database.is_file():
        raise ValueError("Missing evidence")
    with study._active("resume") as (_, record, linked):
        if not linked:
            raise ValueError("Missing journal link")
        with _open_journal(study._database) as db:
            rows = read_entries(db, run_id)
        identity = {k: record[k] for k in ("project", "investigation", "prompt", "digests")}
        if not rows or rows[0]["kind"] != "tools" or rows[0]["data"] != identity:
            raise ValueError("Incompatible tool journal")
        latest = {row["label"]: row for row in rows[1:]}
        return identity, [
            row["data"]
            for key, row in latest.items()
            if row["data"]["id"] == key and row["data"]["kind"] == row["kind"]
        ]


def _digest(evidence, entry_id):
    identity, entries = evidence
    selected = {_text(entry_id, "entry ID")}
    cited = _with_sources(entries, selected)
    if selected != {row["id"] for row in cited if row["status"] == "ok"}:
        raise ValueError("Cite a successful operation in this study")
    return sha256(_evidence_json([identity, cited]).encode()).hexdigest()


def _lessons(folder):
    path = folder / "memory.json"
    if path.resolve() != path:
        raise ValueError("Unexpected link in project memory")
    return _read(path) if path.exists() else []


def remember(study, entry_id, *, trigger, lesson, kind, exceptions=""):
    """Cite a completed operation. Save counterexamples under the same trigger separately."""
    if kind not in ("win", "mistake") or not isinstance(exceptions, str):
        raise ValueError("Expected kind 'win' or 'mistake' and optional exception text")
    note = dict(
        trigger=_text(trigger, "trigger"),
        lesson=_text(lesson, "lesson"),
        kind=kind,
        exceptions=exceptions,
    )
    source = {k: study._identity[k] for k in ("project", "investigation", "run_id")}
    digest = _digest(_evidence(study._root, **source), entry_id)
    note["source"] = dict(**source, entry_id=entry_id, sha256=digest)
    folder = study._project.path
    with _lock(folder):
        notes = _lessons(folder)
        if note not in notes:
            _save(folder / "memory.json", [*notes, note])
    return note


SOURCES = ("lesson", "finding", "experiment", "hypothesis", "verification")
_UNAVAILABLE = (OSError, sqlite3.Error, ValueError, KeyError, TypeError, RuntimeError)


def _curated(project, read):
    for note in _lessons(project.path):
        try:
            ref = note["source"]
            if ref["project"] != project.path.name:
                continue
            evidence = read(ref["project"], ref["investigation"], ref["run_id"])
            if _digest(evidence, ref["entry_id"]) == ref["sha256"]:
                yield note
        except _UNAVAILABLE:
            continue


def _findings(project, name, row):
    """The catalog records finding text and evidence paths, not artifact content hashes."""
    if not row["findings"]:
        return
    work = (project.path / "investigations" / name / "work").resolve(strict=True)
    for dataset in row["datasets"]:
        project.check_dataset(dataset)
    for key, finding in row["findings"].items():
        artifact = finding["evidence"]
        source = dict(
            project=project.path.name,
            investigation=name,
            finding_id=key,
            artifact=artifact,
            path=row["artifacts"][artifact],
        )
        try:
            _checked_file(work, source["path"])
            if "run" in finding:
                source["run_id"] = finding["run"]
                ref = row["runs"][finding["run"]]
                _checked_file(work, ref["record"])
                if "journal" in ref:
                    _check_run(_checked_file(work, ref["journal"]), ref["run_id"])
        except _UNAVAILABLE:
            continue
        yield dict(
            kind="finding",
            finding_kind=finding["kind"],
            text=finding["text"],
            source=source,
            datasets=row["datasets"],
        )


def _operations(entries, project, name, run, source):
    # A completed solver operation can refute a claim. A recorded prediction has no verdict.
    valid = set()
    for entry in entries:
        kind = entry["kind"]
        if entry["status"] != "ok" or not valid.issuperset(entry["sources"]):
            continue
        valid.add(entry["id"])
        if source and source != kind:
            continue
        inputs, result = entry["inputs"], entry["result"]
        if kind == "experiment":
            data = dict(candidate=inputs["candidate"], result=result)
        elif kind == "hypothesis":
            data = dict(idea=inputs["idea"], prediction=inputs["prediction"])
        elif kind == "verification":
            data = dict(
                formulas=inputs["formulas"],
                result={k: result[k] for k in ("mode", "status", "witness", "reason")},
            )
        else:
            continue
        ref = dict(project=project, investigation=name, run_id=run, entry_id=entry["id"])
        yield dict(kind=kind, source=ref, sources=entry["sources"], **data)


def _documents(project, source, read):
    if source in (None, "lesson"):
        for note in _curated(project, read):
            yield note, " ".join((note["trigger"], note["lesson"], note["exceptions"]))
    if source == "lesson" or not project.path.exists():
        return
    for name in _children(project.path / "investigations"):
        try:
            row = project.describe(name)["investigations"][name]
            if source in (None, "finding"):
                for finding in _findings(project, name, row):
                    yield finding, finding["text"]
        except _UNAVAILABLE:
            continue
        if source == "finding":
            continue
        for run, ref in row["runs"].items():
            if ref.get("journal") != f"runs/{run}/study.sqlite":
                continue
            try:
                _, entries = read(project.path.name, name, run)
                for hit in _operations(entries, project.path.name, name, run, source):
                    text = " ".join(
                        _evidence_json(v)
                        for k, v in hit.items()
                        if k not in ("kind", "source", "sources")
                    )
                    if hit["kind"] == "verification" and hit["result"]["status"] == "refuted":
                        text += " counterexample"
                    yield hit, text
            except _UNAVAILABLE:
                continue


def _rank(documents, terms):
    """Okapi BM25 across the selected corpus. Equal scores retain catalog order."""
    matches, df = [], Counter()
    size = total = 0
    for record, text in documents:
        words = re.findall(r"[^\W_]+", text.casefold())
        size += 1
        total += len(words)
        counts = Counter(w for w in words if w in terms)
        if counts:
            df.update(counts.keys())
            matches.append((record, len(words), counts))
    if not matches:
        return []
    avg = total / size
    idf = {term: log1p((size - n + 0.5) / (n + 0.5)) for term, n in df.items()}

    def score(match):
        record, length, counts = match
        # A longer caveat shouldn't demote a curated lesson with the same trigger.
        relative = 1 if "lesson" in record else length / avg
        norm = 1.2 * (0.25 + 0.75 * relative)
        return sum(idf[t] * (2.2 * count) / (count + norm) for t, count in counts.items())

    return [record for record, _, _ in sorted(matches, key=score, reverse=True)]


def recall(project, query, *, include_projects=(), limit=5, source=None, root=None):
    """Rank local lessons, findings and completed agent-directed entries without writing an index."""
    if not isinstance(include_projects, (tuple, list)) or type(limit) is not int or limit < 1:
        raise ValueError("Expected a sequence of project names and a positive limit")
    if source is not None and source not in SOURCES:
        raise ValueError(f"Unknown recall source: {source}")
    home = data_root(root)
    terms = _tokens(_text(query, "query"))
    scope = [Project(home / "projects", name) for name in (project, *include_projects)]
    read = cache(lambda p, i, r: _evidence(home, p, i, r))
    docs = (doc for p in {p.path: p for p in scope}.values() for doc in _documents(p, source, read))
    return _rank(docs, terms)[:limit] if terms else []

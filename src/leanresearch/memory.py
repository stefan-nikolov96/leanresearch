"""Optional, local research lessons. The host chooses what to save and when to look."""

from functools import cache
from hashlib import sha256
import sqlite3

from .config import data_root
from .discovery import _tokens
from .evidence import _with_sources
from .journal import _evidence_json, read_entries
from .projects import Project, _open_journal, _read, _text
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


def recall(project, query, *, include_projects=(), limit=5, root=None):
    """Match structural terms in triggers, then lesson text. Skip stale or unavailable evidence."""
    if not isinstance(include_projects, (tuple, list)) or type(limit) is not int or limit < 1:
        raise ValueError("Expected a sequence of project names and a positive limit")
    root = data_root(root)
    terms = _tokens(_text(query, "query"))
    ranked = []
    for name in dict.fromkeys((project, *include_projects)):
        for note in _lessons(Project(root / "projects", name).path):
            if note["source"]["project"] != name:
                continue
            score = tuple(len(terms & _tokens(note[key])) for key in ("trigger", "lesson"))
            if any(score):
                ranked.append((score, note))

    read = cache(_evidence)
    matches = []
    for _, note in sorted(ranked, key=lambda pair: pair[0], reverse=True):
        ref = note["source"]
        try:
            evidence = read(root, ref["project"], ref["investigation"], ref["run_id"])
            if _digest(evidence, ref["entry_id"]) == ref["sha256"]:
                matches.append(note)
        except (OSError, sqlite3.Error, ValueError, KeyError, TypeError):
            continue
        if len(matches) == limit:
            break
    return matches

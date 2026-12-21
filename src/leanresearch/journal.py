"""Small local evidence journal. No implicit network calls or automatic decisions."""
from __future__ import annotations

from dataclasses import asdict, is_dataclass
from fractions import Fraction
import json
import sqlite3
from contextlib import closing
from pathlib import Path

# Sibling journals and LangGraph checkpoints compete for the same SQLite writer.
BRANCH_BUSY_SECONDS = 30


def _evidence_json(data) -> str:
    """Serialize a tool result consistently for the journal and its readers."""

    def encode(v):
        if isinstance(v, Fraction):
            return str(v)
        if is_dataclass(v):
            return asdict(v)
        raise TypeError(f"Unsupported evidence type: {type(v).__name__}")

    return json.dumps(data, default=encode, allow_nan=False, sort_keys=True, ensure_ascii=False)


class Journal:
    def __init__(self, path: str | Path, *, timeout: float = 5):
        self.path = Path(path)
        self._timeout = timeout
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as db, db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS evidence(
                id INTEGER PRIMARY KEY, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
                run TEXT NOT NULL, kind TEXT NOT NULL, label TEXT NOT NULL, data TEXT NOT NULL)"""
            )

    def _connect(self):
        return closing(sqlite3.connect(self.path, timeout=self._timeout))

    def record(self, run: str, kind: str, label: str, data) -> int:
        """Append serializable evidence. Label it with the question or decision it supports."""
        if not all(isinstance(k, str) and k.strip() for k in (run, kind, label)):
            raise ValueError("run, kind and label must be nonempty strings")

        blob = _evidence_json(data)
        with self._connect() as db, db:
            return db.execute(
                "INSERT INTO evidence(run,kind,label,data) VALUES(?,?,?,?)",
                (run, kind, label, blob),
            ).lastrowid

    def entries(self, run: str) -> list[dict]:
        with self._connect() as db:
            return read_entries(db, run)


def read_entries(db, run, limit=-1):
    rows = db.execute("SELECT * FROM evidence WHERE run=? ORDER BY id LIMIT ?", (run, limit))
    rows.row_factory = sqlite3.Row
    return [{**dict(row), "data": json.loads(row["data"])} for row in rows]


def copy_prefix(db, source, target, spec, callbacks):
    """Keep the original callback positions and timestamps in the new run."""
    if db.execute("SELECT 1 FROM evidence WHERE run=?", (target,)).fetchone():
        raise ValueError("Run ID already exists")
    db.execute(
        "INSERT INTO evidence(run,kind,label,data) VALUES(?,?,?,?)",
        (
            target,
            "research",
            spec.get("prompt") or spec["objective"]["question"],
            _evidence_json(spec),
        ),
    )
    copied = db.execute(
        """INSERT INTO evidence(created,run,kind,label,data)
        SELECT created,?,kind,label,data FROM evidence
        WHERE run=? ORDER BY id LIMIT ? OFFSET 1""",
        (target, source, callbacks),
    )
    if copied.rowcount != callbacks:
        raise ValueError("Missing evidence for saved checkpoint")

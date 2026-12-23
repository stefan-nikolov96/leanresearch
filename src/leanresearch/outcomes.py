"""Host-only feedback and descriptive counts from the local research catalog."""

from collections import Counter
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

from .criteria import finite_number
from .journal import read_entries
from .projects import Project, _children, _open_journal, _read


def _feedback_file(folder):
    path = folder / "feedback.jsonl"
    if path.is_symlink() or (path.exists() and not path.is_file()):
        raise ValueError(f"Expected a local feedback file at {path}")
    return path


def feedback(
    root: Path,
    project: str,
    investigation: str,
    *,
    useful: bool | None = None,
    implemented: bool | None = None,
    note: str | None = None,
) -> dict:
    """Append only supplied answers, leaving the manifest and workspace untouched."""
    host = Project(Path(root) / "projects", project)
    host.describe(investigation)
    answers = {}
    for field, value in (("useful", useful), ("implemented", implemented)):
        if value is not None:
            if type(value) is not bool:
                raise ValueError(f"Expected a boolean for {field}")
            answers[field] = value
    if note is not None:
        if not isinstance(note, str) or not note.strip():
            raise ValueError("Expected a nonempty note")
        answers["note"] = note.strip()
    if not answers:
        raise ValueError("Supply useful, implemented or a note")
    entry = dict(recorded_at=datetime.now(timezone.utc).isoformat(), **answers)
    path = _feedback_file(host.path / "investigations" / investigation)
    with path.open("a", encoding="utf-8") as stream:
        stream.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def _latest(folder):
    answers = {}
    path = _feedback_file(folder)
    if path.exists():
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                answers.update(json.loads(line))
    return answers


def _workspace_file(work, name):
    path = (work / name).resolve(strict=True)
    if not path.is_relative_to(work) or not path.is_file():
        raise ValueError(f"Expected a file inside {work}, got {name!r}")
    return path


def _origin(header):
    if isinstance(header, dict) and isinstance(origin := header.get("origin"), dict):
        if type(origin.get("callbacks")) is int and origin["callbacks"] >= 0:
            return origin


def _journal(file, run_id, registered):
    """Include exploratory children once, excluding the copied prefix of each fork."""
    with _open_journal(file) as db:
        entries = read_entries(db, run_id)
        if not entries:
            raise ValueError("Missing run evidence")
        if entries[0]["kind"] != "research":
            return entries
        if origin := _origin(entries[0]["data"]):
            return entries[1 + origin["callbacks"] :]
        for child, raw in db.execute("SELECT run,data FROM evidence WHERE kind='research'"):
            source = _origin(json.loads(raw))
            if source and source.get("root_run_id") == run_id and (file, child) not in registered:
                branch = read_entries(db, child)[1 + source["callbacks"] :]
                entries.extend(e for e in branch if e["kind"] not in ("selection", "confirmation"))
        return entries


_EVENTS = dict(
    experiment="experiments",
    verification="verifications",
    diagnostic="diagnostics",
    screen="screens",
    audit="audits",
    search="searches",
)
_IMPACTS = dict(
    changed="citations_changed", confirmed="citations_confirmed", citation_only="citations_only"
)
_SELECTIONS = ("handoff", "unconfirmed", "retained", "failed")
_STATUSES = (*_SELECTIONS, "running", "interrupted", "searching", "paused", "recommended")
_COUNTS = (
    "runs",
    "journals",
    "unreadable_journals",
    "indexed_experiments",
    "findings",
    *_EVENTS.values(),
    "challenges",
    "search_impact_notes",
    *_IMPACTS.values(),
)


def _objects(values):
    return [v for v in values if isinstance(v, dict)] if isinstance(values, list) else []


def _attempts(data):
    """Standalone journals can use arbitrary JSON, including unrelated timing fields."""
    for reply in [*_objects(data.get("invalid_attempts")), *_objects(data.get("retries")), data]:
        timing = reply.get("timing")
        if isinstance(timing, dict) and type(timing.get("external")) is bool:
            if finite_number(timing.get("turnaround_ms")) and timing["turnaround_ms"] >= 0:
                yield dict(timing, attempts=1)


def _evidence(counts, entries, status, samples):
    for entry in entries:
        kind = entry["kind"]
        data = entry["data"] if isinstance(entry["data"], dict) else {}
        if kind in _EVENTS and "shared_step" not in data:
            counts[_EVENTS[kind]] += 1
        if kind == "selection" and data.get("status") in _SELECTIONS:
            status = data["status"]
        if kind == "confirmation" and status == "unconfirmed" and type(data.get("accept")) is bool:
            status = "recommended" if data["accept"] else "retained"
        if kind in ("research", "selection", "confirmation"):
            continue
        samples.extend(_attempts(data))
        if (kind == "challenge" and data.get("status") == "ok") or (
            kind in ("screen", "audit") and data.get("next") == "argue"
        ):
            counts["challenges"] += 1
        # A failed proposal freezes the run without accepting any citations.
        if kind == "discover" and data.get("next") != "freeze" and not data.get("error"):
            result = data.get("result")
            if not isinstance(result, dict):
                continue
            counts["search_impact_notes"] += bool(result.get("search_impact"))
            direct = [p.get("citation") for p in _objects(result.get("proposals"))]
            for cite in _objects(direct) + _objects(result.get("citations")):
                impact = cite.get("impact")
                if isinstance(impact, str) and impact in _IMPACTS:
                    counts[_IMPACTS[impact]] += 1
    return status


def _timing(samples):
    """Sum only timed attempts. A missing worker duration leaves its total unknown."""
    timed = [row for row in samples if row["attempts"]]
    result = dict(attempts=sum(row["attempts"] for row in timed))
    for key in ("turnaround_ms", "execution_ms", "waiting_ms"):
        values = [row.get(key) for row in timed]
        result[key] = sum(values) if values and all(map(finite_number, values)) else None
    return result


def _investigation(project, name, row):
    folder = project.path / "investigations" / name
    work = (folder / "work").resolve()
    runs = row["runs"]
    registered = {
        ((work / r["journal"]).resolve(), r["run_id"]) for r in runs.values() if "journal" in r
    }
    managed = 0
    counts = dict.fromkeys(_COUNTS, 0)
    counts.update(runs=len(runs), findings=len(row["findings"]))
    outcomes = Counter()
    samples = []
    for key, run in runs.items():
        status = "unknown"
        counts["indexed_experiments"] += len(run.get("experiments", {}))
        if run["record"] == f"runs/{key}/record.json":
            record = _read(_workspace_file(work, run["record"]))
            identity = dict(project=project.path.name, investigation=name, run_id=key)
            if (
                isinstance(record, dict)
                and record.get("workflow") in ("B", "tools")
                and identity.items() <= record.items()
            ):
                managed += 1
                if record.get("status") in _STATUSES:
                    status = record["status"]
        if "journal" in run:
            try:
                file = _workspace_file(work, run["journal"])
                entries = _journal(file, run["run_id"], registered)
            except (OSError, sqlite3.Error, ValueError):
                counts["unreadable_journals"] += 1
            else:
                counts["journals"] += 1
                status = _evidence(counts, entries, status, samples)
        outcomes[status] += 1
    return dict(
        project=project.path.name,
        investigation=name,
        question=row["question"],
        problem=row.get("problem"),
        managed=bool(runs) and managed == len(runs),
        feedback=_latest(folder),
        outcomes=dict(outcomes),
        timing=_timing(samples),
        **counts,
    )


def _totals(rows):
    result = {key: sum(row[key] for row in rows) for key in _COUNTS}
    answers = [row["feedback"] for row in rows if row["feedback"]]
    for field in ("useful", "implemented"):
        result[field] = sum(answer.get(field) is True for answer in answers)
        result[field + "_answers"] = sum(field in answer for answer in answers)
    return dict(
        investigations=len(rows),
        feedback=len(answers),
        outcomes=dict(sum((Counter(row["outcomes"]) for row in rows), Counter())),
        timing=_timing(row["timing"] for row in rows),
        **result,
    )


def summary(root: Path, project: str | None = None) -> dict:
    """Read the catalog and committed evidence without opening study checkpoints."""
    catalog = Path(root) / "projects"
    names = [project] if project is not None else (_children(catalog) if catalog.exists() else [])
    rows = []
    for name in names:
        host = Project(catalog, name)
        for key, row in host.describe()["investigations"].items():
            rows.append(_investigation(host, key, row))
    return dict(
        investigations=rows,
        totals=_totals(rows),
        managed=_totals([row for row in rows if row["managed"]]),
        archived=_totals([row for row in rows if not row["managed"]]),
    )

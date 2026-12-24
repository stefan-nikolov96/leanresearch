"""Views over current study entries in journal order, with sources before their users."""

from .comparison import analyze_comparison


def _with_sources(entries, selected):
    for entry in reversed(entries):
        if entry["id"] in selected:
            selected.update(entry["sources"])
    return [entry for entry in entries if entry["id"] in selected]


def dossier(entries, target=None):
    """Return all work, or the target, its follow-ups and the sources behind each."""
    if target is None:
        return list(entries)
    if not any(entry["id"] == target for entry in entries):
        raise ValueError(f"Unknown entry: {target}")
    selected = {target}
    for entry in entries:
        if not selected.isdisjoint(entry["sources"]):
            selected.add(entry["id"])
    return _with_sources(entries, selected)


def compare(entries, ids, *, analyze=False, directions=None):
    """Read completed experiments in order, optionally comparing them to the first."""
    if (
        not isinstance(ids, (list, tuple))
        or len(ids) < 2
        or not all(isinstance(key, str) for key in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("Compare at least two distinct experiment IDs")
    index = {entry["id"]: entry for entry in entries}
    rows = []
    for key in ids:
        entry = index.get(key)
        if not entry or entry["kind"] != "experiment" or entry["status"] != "ok":
            raise ValueError(f"Expected a completed experiment: {key}")
        rows.append({field: entry[field] for field in ("id", "inputs", "sources", "result")})
    if type(analyze) is not bool:
        raise ValueError("Expected boolean analyze")
    if analyze:
        return analyze_comparison(rows, directions)
    if directions is not None:
        raise ValueError("Metric directions require analyze=True")
    return rows


def review_packet(question, entries, target):
    """Omit earlier challenges. The host must check free text for copied verdicts."""
    visible = [
        entry
        for entry in _with_sources(entries, {target})
        if entry["status"] == "ok" and entry["kind"] != "challenge"
    ]
    ids = {entry["id"] for entry in visible}
    if target not in ids:
        raise ValueError(f"Expected completed evidence to review: {target}")
    evidence = [
        dict(entry, sources=[key for key in entry["sources"] if key in ids]) for entry in visible
    ]
    return dict(question=question, target=target, entries=evidence)

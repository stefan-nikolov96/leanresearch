"""Measure callback costs without feeding them back into the research policy."""

from contextlib import contextmanager
from time import perf_counter, time as now

from .criteria import finite_number


@contextmanager
def local(retries):
    timing = dict(external=False)
    dispatched = now()
    waiting = 0
    if retries:
        dispatched = retries[-1]["timing"]["completed_at"]
        waiting = max(0, (now() - dispatched) * 1000)
    start = perf_counter()
    yield timing
    elapsed = (perf_counter() - start) * 1000
    timing.update(
        dispatched_at=dispatched,
        completed_at=now(),
        turnaround_ms=elapsed + waiting,
        execution_ms=elapsed,
        waiting_ms=waiting,
    )


def external(dispatched, execution_ms):
    completed = now()
    elapsed = (completed - dispatched) * 1000
    if elapsed < 0:
        raise ValueError("Submission clock precedes request dispatch")
    if execution_ms is not None and not (
        finite_number(execution_ms) and 0 <= execution_ms <= elapsed
    ):
        raise ValueError("execution_ms must be between zero and the request turnaround")
    return dict(
        external=True,
        dispatched_at=dispatched,
        completed_at=completed,
        turnaround_ms=elapsed,
        execution_ms=execution_ms,
        waiting_ms=None if execution_ms is None else elapsed - execution_ms,
    )


def summarize(entries, state):
    """Count each timed response once, including corrections still in the checkpoint."""
    totals = {}

    def add(phase, response):
        if "timing" not in response:
            return  # Older journal entries did not record timing.
        sample = response["timing"]
        row = totals.setdefault(
            phase, dict(attempts=0, external=0, turnaround_ms=0, execution_ms=0, waiting_ms=0)
        )
        row["attempts"] += 1
        row["external"] += int(sample["external"])
        for field in ("turnaround_ms", "execution_ms", "waiting_ms"):
            if sample[field] is None:
                row[field] = None
            elif row[field] is not None:
                row[field] += sample[field]

    for entry in entries:
        if entry["kind"] not in ("research", "selection", "confirmation"):
            data = entry["data"]
            for attempt in data.get("invalid_attempts", []):
                add(entry["kind"], attempt)
            for attempt in data.get("retries", []):
                add(entry["kind"], attempt)
            add(entry["kind"], data)
    for attempt in state.get("review_attempts", []):
        add(state["phase"], attempt)
    return totals

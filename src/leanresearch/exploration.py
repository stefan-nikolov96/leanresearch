"""One optional, durable fan-out over an agent's chosen experiments."""

from hashlib import sha256
from typing import TypedDict
from uuid import uuid4

from .journal import _evidence_json
from .projects import _text


class _Batch(TypedDict):
    count: int


def _attempts(records, key):
    attempts = [
        row
        for row in records.values()
        if row["kind"] == "experiment" and row["inputs"].get("batch") == key
    ]
    completed = {row["inputs"]["slot"]: row for row in attempts if row["status"] == "ok"}
    return len(attempts), completed


def explore(session, candidates, run, evaluator, sources, key, budget, parallelism):
    """Charge each dispatch, including failed and interrupted work, before retrying."""
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langgraph.graph import END, START, StateGraph
        from langgraph.types import Send
    except ImportError as exc:
        raise ImportError("Install leanresearch[langgraph] to use explore") from exc

    _text(key, "batch key")
    if not isinstance(candidates, list) or not candidates:
        raise ValueError("Expected a nonempty list of candidates")
    if type(parallelism) is not int or parallelism < 1:
        raise ValueError("Expected positive integer parallelism")
    if type(budget) is not int or budget < len(candidates):
        raise ValueError("The attempt budget must cover all candidates")

    # Bind order and content without exposing sibling candidates in review packets.
    inputs = dict(
        candidates_sha256=sha256(_evidence_json(candidates).encode()).hexdigest(),
        count=len(candidates),
        evaluator=evaluator,
        budget=budget,
    )
    plan = session.request("exploration", inputs, sources, key)
    if key not in session.records:
        # Metadata only. A single commit leaves no half-created plan on restart.
        plan.update(status="ok", result=uuid4().hex, elapsed_ms=0)
        session.journal.record(session.run_id, "exploration", key, plan)
        session.records[key] = plan
    used, completed = _attempts(session.records, key)
    missing = len(candidates) - len(completed)
    if used + missing > budget:
        raise ValueError("Remaining attempt budget cannot cover the unfinished experiments")
    if missing:

        def dispatch(state):
            return [Send("evaluate", slot) for slot in range(state["count"])]

        def evaluate(slot):
            # A journal commit can precede the scheduler's checkpoint.
            if slot not in completed:
                data = dict(candidate=candidates[slot], evaluator=evaluator, batch=key, slot=slot)
                session.call("experiment", data, lambda x: run(x["candidate"]), [key], None)

        graph = StateGraph(_Batch)
        graph.add_node("evaluate", evaluate)
        graph.add_conditional_edges(START, dispatch)
        graph.add_edge("evaluate", END)
        config = dict(configurable=dict(thread_id=plan["result"]), max_concurrency=parallelism)
        with SqliteSaver.from_conn_string(str(session.journal.path)) as saver:
            app = graph.compile(checkpointer=saver)
            start = None if saver.get_tuple(config) else dict(count=len(candidates))
            app.invoke(start, config, durability="sync")

        _, completed = _attempts(session.read_records(), key)
        if len(completed) != len(candidates):
            raise ValueError("Missing evidence for a completed exploration")
    return [completed[i] for i in range(len(candidates))]

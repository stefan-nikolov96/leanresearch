"""Checkpoint recovery and frozen decisions for the reviewed LangGraph workflow."""

from functools import partial
import sys

from . import telemetry
from .journal import BRANCH_BUSY_SECONDS
from .solution import checked_steps


def _langgraph():
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise ImportError(
            "Install leanresearch[langgraph] to run a reviewed investigation"
        ) from exc
    return StateGraph, START, END, SqliteSaver


class RetrySearch(Exception):
    """Only raised for a failed read that has attempts remaining."""


def search_limit(spec):
    return spec.get("search_concurrency", 1 if "search" in spec["tools"] else 2)


def _search_retry(attempts):
    from langgraph.types import RetryPolicy

    return RetryPolicy(max_attempts=attempts, retry_on=RetrySearch) if attempts > 1 else None


def search_batch(queries, lookup, attempts):
    """Submit one durable task per distinct query and join in the original order."""
    from langgraph.func import task

    retry = _search_retry(attempts)

    def submit(query, step):
        retries = []

        @task(retry_policy=retry)
        def lean_finder(query, step):
            return dict(query=query, step=step, outcome=lookup(query, step, retries))

        return lean_finder(query, step)

    # LangGraph replays task results by position. Even on a partial journal
    # commit, schedule the full original sequence before reading any result.
    jobs = {q: submit(q, step) for q, step in queries.items()}
    outcomes = {}
    for query, job in jobs.items():
        saved = job.result()
        if saved["query"] != query or saved["step"] != queries[query]:
            raise ValueError("Saved lookup does not match pending question")
        outcomes[query] = saved["outcome"]
    return outcomes


def _add_decision(graph, end, entries, append, confirm):
    """Freeze the selection before any independent confirmation."""

    def selection(state):
        return {k: state[k] for k in ("nomination", "reason", "status")}

    def freeze(state):
        index = 1 + state["callbacks"]
        if len(entries) == index:
            append("selection", state["reason"], selection(state))
        elif (
            len(entries) != index + 1
            or entries[index]["kind"] != "selection"
            or entries[index]["data"] != selection(state)
        ):
            raise ValueError("Conflicting nomination")
        return state

    def evaluate(state):
        index = 1 + state["callbacks"]
        if (
            len(entries) not in (index + 1, index + 2)
            or entries[index]["kind"] != "selection"
            or entries[index]["data"] != selection(state)
        ):
            raise ValueError("Missing or incompatible frozen selection")
        source = checked_steps(state, entries)
        trial = entries[source.get("experiment_step") or source["verification_step"]]
        if len(entries) == index + 1:
            append("confirmation", f"Frozen {trial['kind']}", confirm(trial["data"]))
        decision = entries[-1]
        if (
            decision["kind"] != "confirmation"
            or not isinstance(decision["data"], dict)
            or type(decision["data"].get("accept")) is not bool
        ):
            raise ValueError("Invalid saved confirmation")
        status = "recommended" if decision["data"]["accept"] else "retained"
        return {**state, "status": status}

    graph.add_node("freeze", freeze)
    graph.add_node("confirm", evaluate)
    graph.add_conditional_edges(
        "freeze",
        lambda s: "confirm" if s["nomination"] and confirm is not None else end,
        ["confirm", end],
    )
    graph.add_edge("confirm", end)


def request(packet):
    """Wait inside a graph node, outside callback exception handling."""
    from langgraph.types import interrupt

    return interrupt(dict(packet, dispatched_at=telemetry.now()))


def check_spec(state, spec):
    """Lineage belongs to the saved run. All caller-supplied settings must match."""
    saved = state and state.get("spec")
    if not saved or {k: v for k, v in saved.items() if k != "origin"} != spec:
        raise ValueError("Missing or incompatible saved investigation")


def assignments(checkpoint_id, choices):
    """Derive the same neutral child IDs during dispatch, recovery and inspection."""
    return {f"explore-{checkpoint_id}-{i}": item for i, item in enumerate(choices)}


def interrupted_submission(snapshot):
    """A failed task can retain both the original interrupt and its submitted reply."""
    return any(task.interrupts and task.error is not None for task in snapshot.tasks)


def _drive(
    graph, saver, database, run_id, initial, entries, *, resume, submission, interrupt_before
):
    """Resume a matching investigation and preserve its original pause boundary."""
    # LangGraph requires a positive integer. Allow every step the journal can index.
    config = {"configurable": {"thread_id": run_id}, "recursion_limit": sys.maxsize}
    if (limit := search_limit(initial["spec"])) > 1:
        config["max_concurrency"] = limit
    with saver.from_conn_string(str(database)) as store:
        if resume == "branch":
            store.conn.execute(f"PRAGMA busy_timeout={BRANCH_BUSY_SECONDS * 1000}")
        app = graph.compile(checkpointer=store)
        current = app.get_state(config)
        if resume:
            check_spec(current.values, initial["spec"])
            initial["pause"] = current.values["pause"]
            if not entries:
                # The first synchronous checkpoint can precede the first journal insert.
                if current.next != (initial["phase"],) or current.values != initial:
                    raise ValueError("Missing evidence for saved investigation")
            elif entries[0]["kind"] != "research" or entries[0]["data"] != current.values["spec"]:
                raise ValueError("Incompatible evidence for saved investigation")
        elif current.values or entries:
            raise ValueError("Run ID already exists. Resume or choose a new ID.")
        # A reply may be saved by LangGraph before the journal insert, or in
        # the journal before the next checkpoint. Recover it before redispatch.
        ahead = interrupted_submission(current) or (
            current.next
            and len(entries) > 1 + current.values["callbacks"] + int(current.next == ("confirm",))
        )
        if ahead and (resume == "inspect" or submission is not None):
            raise ValueError("Resume to recover the committed response first")
        command = None if resume else initial
        if submission is not None:
            from langgraph.types import Command

            if len(current.interrupts) != 1 or current.interrupts[0].id != submission["id"]:
                raise ValueError("Stale or unknown request ID")
            submission["timing"] = telemetry.external(
                current.interrupts[0].value["dispatched_at"], submission.pop("execution_ms")
            )
            command = Command(resume={submission["id"]: submission})

        # Pending task writes can survive a failed checkpoint even when next is empty.
        recover = (current.next or current.tasks) and (not current.interrupts or ahead)
        if resume == "branch" and current.next == ("correct_review",) and not ahead:
            # Only an explicit child.resume() should request a replacement review.
            recover = False
        if resume != "inspect" and (command is not None or recover):
            stops = list(interrupt_before)
            if initial["pause"]:
                stops.append("confirm")
            app.invoke(
                command,
                config,
                durability="sync",
                interrupt_before=stops,
            )
            current = app.get_state(config)
        result = dict(current.values)
        if "exploration" in result:
            checkpoint = current.config["configurable"]["checkpoint_id"]
            result["branch_ids"] = list(assignments(checkpoint, result["exploration"]))
        if current.next or current.tasks:
            result["status"] = "paused"
        if current.interrupts:
            (waiting,) = current.interrupts
            result["pending"] = dict(waiting.value, id=waiting.id)
        result["confirmation"] = (
            entries[-1]["data"] if entries and entries[-1]["kind"] == "confirmation" else None
        )
        return result


def build(spec, entries, append, advance, phases, confirm):
    """Connect research steps to the checkpoint and confirmation boundaries."""
    StateGraph, START, END, saver = _langgraph()
    interactive = spec.get("interactive", False)

    def route(state):
        if "exploration" in state:
            # Commit the request before the host prepares independent threads.
            return END
        attempts = state.get("review_attempts")
        if attempts and "request_id" not in attempts[-1]:
            return "correct_review"
        return state["phase"]

    graph = StateGraph(dict)
    for phase in phases:
        retry = None
        if phase == "search" and search_limit(spec) == 1:
            retry = _search_retry(spec.get("search_attempts", 1))
        graph.add_node(phase, partial(advance, phase), retry_policy=retry)
        graph.add_conditional_edges(phase, route)
    if interactive:
        graph.add_node("correct_review", lambda state: advance(state["phase"], state))
        graph.add_conditional_edges("correct_review", route)
    graph.add_edge(START, "reconnaissance")
    _add_decision(graph, END, entries, append, confirm)
    return graph, saver


def drive(database, run_id, initial, entries, append, advance, phases, confirm, resume, submission):
    graph, saver = build(initial["spec"], entries, append, advance, phases, confirm)
    return _drive(
        graph,
        saver,
        database,
        run_id,
        initial,
        entries,
        resume=resume,
        submission=submission,
        interrupt_before=("correct_review",) if initial["spec"].get("interactive") else (),
    )

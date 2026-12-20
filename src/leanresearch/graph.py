"""Checkpoint recovery and frozen decisions for the reviewed LangGraph workflow."""

from copy import deepcopy
from functools import partial
import json
import sys

from . import telemetry
from .journal import _evidence_json


def _langgraph():
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise ImportError(
            "Install leanresearch[langgraph] to run a reviewed investigation"
        ) from exc
    return StateGraph, START, END, SqliteSaver


def _attempt(call):
    # A failed callback is evidence. A failed journal write must escape for recovery.
    try:
        return dict(result=json.loads(_evidence_json(call())), error=None)
    except Exception as exc:
        return dict(result=None, error=f"{type(exc).__name__}: {exc}")


def _confirm(callback, trial):
    trial = {k: v for k, v in trial.items() if k != "timing"}
    result = _attempt(lambda: callback(deepcopy(trial)))
    response = result["result"]
    if not isinstance(response, dict) or type(response.get("accept")) is not bool:
        error = result["error"] or "ValueError: Confirmation must return a boolean accept field"
        return dict(accept=False, error=error)
    return response


def _add_decision(graph, end, entries, append, confirm, step_for):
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
        step = step_for(state)
        trial = entries[step]
        if trial["kind"] != "experiment" or trial["data"]["step"] != step or trial["data"]["error"]:
            raise ValueError("Invalid frozen experiment")
        if len(entries) == index + 1:
            append("confirmation", "Frozen experiment", _confirm(confirm, trial["data"]))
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


def _drive(
    graph, saver, database, run_id, initial, entries, *, resume, submission, interrupt_before
):
    """Resume a matching investigation and preserve its original pause boundary."""
    # LangGraph requires a positive integer. Allow every step the journal can index.
    config = {"configurable": {"thread_id": run_id}, "recursion_limit": sys.maxsize}
    with saver.from_conn_string(str(database)) as store:
        app = graph.compile(checkpointer=store)
        current = app.get_state(config)
        if resume:
            if not current.values or current.values.get("spec") != initial["spec"]:
                raise ValueError("Missing or incompatible saved investigation")
            initial["pause"] = current.values["pause"]
            if not entries:
                # The first synchronous checkpoint can precede the first journal insert.
                if current.next != (initial["phase"],) or current.values != initial:
                    raise ValueError("Missing evidence for saved investigation")
            elif entries[0]["kind"] != "research" or entries[0]["data"] != initial["spec"]:
                raise ValueError("Incompatible evidence for saved investigation")
        elif current.values or entries:
            raise ValueError("Run ID already exists. Resume or choose a new ID.")
        # A crash can leave a committed reply ahead of the checkpoint. Replay
        # that row on resume, without exposing the obsolete interrupt again.
        ahead = current.next and len(entries) > (
            1 + current.values["callbacks"] + int(current.next == ("confirm",))
        )
        if ahead and (resume == "inspect" or submission is not None):
            raise ValueError("Resume to recover the committed response before inspection")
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
        if current.next or current.tasks:
            result["status"] = "paused"
        if current.interrupts:
            (waiting,) = current.interrupts
            result["pending"] = dict(waiting.value, id=waiting.id)
        result["confirmation"] = (
            entries[-1]["data"] if entries and entries[-1]["kind"] == "confirmation" else None
        )
        return result


def drive(database, run_id, initial, entries, append, advance, phases, confirm, resume, submission):
    """Connect the serial research steps to the checkpoint and confirmation boundaries."""
    StateGraph, START, END, saver = _langgraph()
    interactive = initial["spec"].get("interactive", False)

    def route(state):
        attempts = state.get("review_attempts")
        if attempts and "request_id" not in attempts[-1]:
            return "correct_review"
        return state["phase"]

    graph = StateGraph(dict)
    for phase in phases:
        graph.add_node(phase, partial(advance, phase))
        graph.add_conditional_edges(phase, route)
    if interactive:
        graph.add_node("correct_review", lambda state: advance(state["phase"], state))
        graph.add_conditional_edges("correct_review", route)
    graph.add_edge(START, "reconnaissance")
    _add_decision(
        graph,
        END,
        entries,
        append,
        confirm,
        lambda s: s["dossiers"][s["nomination"]]["experiment_step"],
    )
    return _drive(
        graph,
        saver,
        database,
        run_id,
        initial,
        entries,
        resume=resume,
        submission=submission,
        interrupt_before=("correct_review",) if interactive else (),
    )

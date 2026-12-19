"""Optional, sequential LangGraph runner. The caller owns the research policy."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
from pathlib import Path
from typing import Callable, Literal, Mapping, TypedDict

from .journal import Journal, _evidence_json


@dataclass(frozen=True)
class Action:
    """Request one registered operation. Optionally replace the active hypotheses."""

    tool: Literal["discovery", "verification", "experiment"]
    reason: str
    inputs: dict
    hypotheses: list[str] | None = None


@dataclass(frozen=True)
class Finish:
    """Retain the incumbent or nominate a successful experiment by its one-based step."""

    reason: str
    nomination: int | None = None


class _State(TypedDict):
    # Large results stay in the evidence journal, outside the graph's checkpoints.
    spec: dict
    pause: bool
    hypotheses: list[str]
    remaining: int
    pending: dict | None
    status: str
    nomination: int | None
    reason: str


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def _hypotheses(values):
    if not isinstance(values, list) or not all(map(_text, values)):
        raise ValueError("hypotheses must be a list of nonempty strings")
    return list(values)


def run_research(
    database: str | Path,
    run_id: str,
    *,
    question: str,
    hypotheses: list[str],
    budget: int,
    decide: Callable[[dict], Action | Finish],
    tools: Mapping[str, Callable],
    confirm: Callable[[dict], dict] | None = None,
    resume: bool = False,
    pause: bool = False,
) -> dict:
    """Run a bounded investigation with local SQLite checkpoints and journal entries.

    The decision policy sees question, hypotheses, remaining calls and ordered history.
    A registered tool receives keyword arguments. Each attempt costs one call, even on
    failure. The policy may finish after the last result. Confirmation is separate and
    receives only the frozen experiment. It must return a dict with a boolean "accept".

    Use one writer per run and trusted, repeatable callbacks. A process killed inside
    a callback before it records evidence may repeat the callback on recovery.
    """
    try:
        from langgraph.checkpoint.sqlite import SqliteSaver
        from langgraph.graph import END, START, StateGraph
    except ImportError as exc:
        raise ImportError("Install leanresearch[langgraph] to use run_research") from exc

    if not _text(question) or not _text(run_id) or str(database) in ("", ":memory:"):
        raise ValueError("Provide a question, a unique run ID and a local database path")
    if type(budget) is not int or budget <= 0:
        raise ValueError("budget must be a positive integer")
    if set(tools) - {"discovery", "verification", "experiment"} or not all(
        map(callable, tools.values())
    ):
        raise ValueError("Register only discovery, verification and experiment callbacks")
    if not callable(decide) or (confirm is not None and not callable(confirm)):
        raise ValueError("Invalid decision or confirmation callback")
    tools = dict(tools)
    spec = dict(
        question=question,
        hypotheses=_hypotheses(hypotheses),
        budget=budget,
        tools=sorted(tools),
        confirm=confirm is not None,
    )
    journal = Journal(database)
    entries = journal.entries(run_id)

    def append(kind, label, data):
        journal.record(run_id, kind, label, data)
        entries.append({"kind": kind, "data": data})

    def history():
        return [entry["data"] for entry in entries if entry["kind"] in tools]

    def choose(state):
        if not entries:
            append("research", question, spec)
        previous = history()
        choice = decide(
            dict(
                question=question,
                hypotheses=list(state["hypotheses"]),
                remaining=state["remaining"],
                history=deepcopy(previous),
            )
        )
        if not isinstance(choice, (Action, Finish)) or not _text(choice.reason):
            raise ValueError("Expected an Action or Finish with a reason")
        if isinstance(choice, Finish):
            n = choice.nomination
            if n is not None:
                if type(n) is not int or not 1 <= n <= len(previous):
                    raise ValueError("Invalid nomination step")
                trial = previous[n - 1]
                if trial["tool"] != "experiment" or trial["error"]:
                    raise ValueError("Only successful experiments can be nominated")
            return dict(
                nomination=n,
                reason=choice.reason,
                status="retained" if n is None else "unconfirmed",
            )
        if state["remaining"] == 0:
            return dict(status="exhausted", reason="No calls left for another action")
        if choice.tool not in tools:
            raise ValueError(f"Unregistered tool: {choice.tool}")
        if not isinstance(choice.inputs, dict) or not all(map(_text, choice.inputs)):
            raise ValueError("Action inputs must be keyword arguments")
        inputs = json.loads(json.dumps(choice.inputs, allow_nan=False))
        active = (
            state["hypotheses"] if choice.hypotheses is None else _hypotheses(choice.hypotheses)
        )
        request = dict(
            step=len(previous) + 1,
            tool=choice.tool,
            reason=choice.reason,
            inputs=inputs,
            hypotheses=active,
        )
        # This node checkpoints the request and its charge before the callback runs.
        return dict(pending=request, remaining=state["remaining"] - 1, hypotheses=active)

    def execute(state):
        request = state["pending"]
        index = request["step"]
        if len(entries) == index:
            try:
                raw = tools[request["tool"]](**deepcopy(request["inputs"]))
                response = dict(result=json.loads(_evidence_json(raw)), error=None)
            except Exception as exc:
                # A failed tool is evidence. A failed journal write must escape for recovery.
                response = dict(result=None, error=f"{type(exc).__name__}: {exc}")
            append(request["tool"], request["reason"], {**request, **response})
        else:
            # Evidence may have committed just before the process lost its checkpoint.
            saved = entries[index]["data"]
            if any(saved[k] != v for k, v in request.items()):
                raise ValueError("Evidence does not match pending action")
        return {"pending": None}

    def freeze(state):
        selection = {k: state[k] for k in ("nomination", "reason", "status")}
        if entries[-1]["kind"] != "selection":
            append("selection", state["reason"], selection)
        elif entries[-1]["data"] != selection:
            raise ValueError("Conflicting nomination")
        return selection

    def evaluate(state):
        if entries[-1]["kind"] != "confirmation":
            trial = history()[state["nomination"] - 1]
            try:
                response = json.loads(_evidence_json(confirm(deepcopy(trial))))
                if not isinstance(response, dict) or type(response.get("accept")) is not bool:
                    raise ValueError("Confirmation must return a boolean accept field")
            except Exception as exc:
                response = {"accept": False, "error": f"{type(exc).__name__}: {exc}"}
            append("confirmation", "Frozen experiment", response)
        accepted = entries[-1]["data"]["accept"]
        return {"status": "recommended" if accepted else "retained"}

    graph = StateGraph(_State)
    graph.add_node("choose", choose)
    graph.add_node("execute", execute)
    graph.add_node("freeze", freeze)
    graph.add_node("confirm", evaluate)
    graph.add_edge(START, "choose")
    graph.add_conditional_edges(
        "choose", lambda s: "execute" if s["pending"] else "freeze", ["execute", "freeze"]
    )
    graph.add_edge("execute", "choose")
    graph.add_conditional_edges(
        "freeze",
        lambda s: "confirm" if s["nomination"] and confirm is not None else END,
        ["confirm", END],
    )
    graph.add_edge("confirm", END)

    config = {"configurable": {"thread_id": run_id}, "recursion_limit": 2 * budget + 6}
    with SqliteSaver.from_conn_string(str(database)) as saver:
        app = graph.compile(checkpointer=saver)
        current = app.get_state(config)
        initial = dict(
            spec=spec,
            pause=pause,
            hypotheses=spec["hypotheses"],
            remaining=budget,
            pending=None,
            nomination=None,
            status="searching",
            reason="",
        )
        if resume:
            if current.values.get("spec") != spec:
                raise ValueError("Missing or incompatible saved investigation")
            initial["pause"] = current.values["pause"]
            if not entries:
                # The first synchronous checkpoint can precede the first journal insert.
                if current.next != ("choose",) or current.values != initial:
                    raise ValueError("Missing evidence for saved investigation")
            elif entries[0]["kind"] != "research" or entries[0]["data"] != spec:
                raise ValueError("Incompatible evidence for saved investigation")
        elif current.values or entries:
            raise ValueError("Run ID already exists. Resume or choose a new ID.")
        if not resume or current.next:
            app.invoke(
                None if resume else initial,
                config,
                durability="sync",
                interrupt_before=["confirm"] if initial["pause"] else [],
            )
            current = app.get_state(config)
        result = dict(current.values)
        result.pop("pending")
        result["question"] = question
        result["history"] = history()
        if current.next:
            result["status"] = "paused"
        result["confirmation"] = (
            entries[-1]["data"] if entries[-1]["kind"] == "confirmation" else None
        )
        return result

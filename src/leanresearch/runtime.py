"""Dispatch local work and reuse already committed responses on recovery."""

from copy import deepcopy
from functools import partial
from hashlib import sha256
import json
from urllib.error import URLError

from . import context, discovery, graph, protocol, telemetry
from .dossier import require as _require
from .journal import Journal, _evidence_json


def _attempt(call):
    # A failed callback is evidence. A failed journal write must escape for recovery.
    try:
        return dict(result=json.loads(_evidence_json(call())), error=None), None
    except Exception as exc:
        return dict(result=None, error=f"{type(exc).__name__}: {exc}"), exc


def _confirm(callback, trial):
    trial = {k: v for k, v in trial.items() if k != "timing"}
    result, _ = _attempt(lambda: callback(deepcopy(trial)))
    response = result["result"]
    if not isinstance(response, dict) or type(response.get("accept")) is not bool:
        error = result["error"] or "ValueError: Confirmation must return a boolean accept field"
        return dict(accept=False, error=error)
    return response


def _transient(error):
    if isinstance(error, discovery.DiscoveryError):
        error = error.__cause__
    if isinstance(error, URLError):
        error = error.reason
    return isinstance(error, (TimeoutError, ConnectionError))


def run(database, run_id, spec, *, actors, tools, confirm, pause, resume, submission):
    interactive = spec.get("interactive", False)
    search_online = spec["search_online"]
    journal = Journal(database)
    entries = journal.entries(run_id)
    cache = (
        journal.path.parent
        / (journal.path.name + ".searches")
        / sha256(run_id.encode()).hexdigest()
    )

    def append(kind, label, data):
        journal.record(run_id, kind, label, data)
        entries.append(dict(kind=kind, data=data))

    def call(phase, view):
        if phase == "search":
            # Only the public mathematical query leaves the investigation.
            query = view["query"].strip()
            if "search" not in tools:
                return discovery.search(query, cache=cache, online=search_online)
            raw = tools["search"](query)
            result = discovery.validate_search(json.loads(_evidence_json(raw)))
            _require(result.query == query, "Search returned a different query")
            return result
        if phase in ("screen", "audit"):
            return actors[phase](view["stage"], view)
        if phase == "verification":
            return tools[phase](**view["formalization"]["verification"])
        if phase == "experiment":
            return tools[phase](**view["design"]["inputs"])
        if phase in ("pilot", "measure", "diagnostic"):
            return tools[phase](view)
        return actors["policy"](phase, view)

    # The serial graph re-enters only the failed lookup node. The journal
    # keeps a single step per query, so citations survive retries.
    retries = []

    def execute(phase, view):
        with telemetry.local(retries) as timing:
            outcome, error = _attempt(lambda: call(phase, deepcopy(view)))
        outcome["timing"] = timing
        if (
            phase == "search"
            and _transient(error)
            and len(retries) + 1 < spec.get("search_attempts", 1)
        ):
            retries.append(outcome)
            raise graph.RetrySearch(outcome["error"]) from error
        if retries:
            outcome["retries"] = retries.copy()
            retries.clear()
        return outcome

    def advance(phase, snapshot):
        if not entries:
            append("research", spec["objective"]["question"], spec)
        state = deepcopy(snapshot)
        step = state["callbacks"] + 1
        view = state["searches"][0] if phase == "search" else context.build_view(state, entries)
        name = view.get("proposal", {}).get("id")
        request = dict(step=step, proposal=name, stage=state["stage"])
        if "review_attempts" in state:
            request["invalid_attempts"] = state.pop("review_attempts")
        if phase == "search":
            request["inputs"] = view
        elif phase == "diagnostic":
            view["step"] = step
            request["comment_id"] = view["comment"]["id"]
        elif phase == "experiment":
            request["inputs"] = view["design"]["inputs"]
        elif phase == "verification":
            request["inputs"] = view["formalization"]["verification"]
        elif phase == "audit":
            request.update(triggers=state["triggers"], screen_step=state.get("blind_step"))
        role = phase if phase in ("screen", "audit") else "policy"
        external = phase != "search" and phase not in tools and actors[role] is None
        # The checkpoint already fixes the phase and its inputs. Recover a committed
        # response if the process stopped between the journal write and the next node.
        saved = len(entries) > step
        if saved:
            entry = entries[step]
            data = entry["data"].copy()
            _require(
                entry["kind"] == phase and all(data[k] == v for k, v in request.items()),
                "Saved response does not match pending phase",
            )
        else:
            _require(len(entries) == step, "Missing review evidence")
            if external:
                reply = graph.request(context.packet(role, phase, view, request))
                data = dict(
                    request,
                    result=reply["result"],
                    request_id=reply["id"],
                    error=None,
                    timing=reply["timing"],
                )
            else:
                data = {**request, **execute(phase, view)}
            if phase == "audit":
                data["elapsed_ms"] = data["timing"]["turnaround_ms"]
        try:
            protocol.apply_response(state, view, data, run_id)
        except ValueError as exc:
            if not saved and (external or (interactive and phase in ("screen", "audit"))):
                # The rejected transition may already have changed comments,
                # opportunities or audit triggers. Only keep its evidence.
                attempt = dict(result=data["result"], error=str(exc), timing=data["timing"])
                if external:
                    attempt["request_id"] = data["request_id"]
                if phase == "audit":
                    attempt["elapsed_ms"] = data["elapsed_ms"]
                attempts = [*snapshot.get("review_attempts", []), attempt]
                return {**snapshot, "review_attempts": attempts}
            state.update(phase="freeze", status="failed", reason=f"{phase}: {exc}")
        if saved:
            _require(data["next"] == state["phase"], "Saved route disagrees with review")
        else:
            append(phase, name or phase, {**data, "next": state["phase"]})
        return state

    initial = protocol.initial_state(spec, pause)
    result = graph.drive(
        database,
        run_id,
        initial,
        entries,
        append,
        advance,
        protocol.PHASES,
        partial(_confirm, confirm) if confirm is not None else None,
        resume,
        submission,
    )
    return context.describe(result, entries)

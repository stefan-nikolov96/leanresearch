"""Public entry points for the reviewed research workflow."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Callable, Literal, Mapping

from . import runtime
from .criteria import finite_number, validate_criteria
from .dossier import _text, fields as _fields, require as _require
from .journal import _evidence_json


def run_reviewed(
    database: str | Path,
    run_id: str,
    *,
    objective: dict,
    policy: Callable[[str, dict], dict],
    screen: Callable[[str, dict], dict],
    audit: Callable[[str, dict], dict],
    tools: Mapping[str, Callable],
    search_online: bool = True,
    confirm: Callable[[dict], dict] | None = None,
    audit_rate: float = 0.1,
    interactive: bool = False,
    pause: bool = False,
    resume: bool | Literal["inspect"] = False,
) -> dict:
    """Run a reviewed study until the policy finishes or a callback fails.

    The policy handles reconnaissance, discovery, prioritization, formalization, design
    and (only on challenge) argumentation. A discover request can query Lean Finder.
    Set search_online=False for local snapshots or supply a trusted search(query) tool.
    Supply a distinct audit callback that runs in a fresh context. The sampling
    rate applies only to routine screens. Every nomination needs an audit.
    With interactive=True a malformed review pauses with a pending_review.
    Use resume="inspect" to read it or resume=True to call the same reviewer
    with the unchanged view at the same step.
    Reviewers receive a stage and a projected view. Experiment and verification
    take keyword inputs. Other tools receive
    the current dossier view. See docs/reviewed.md for the contracts and recovery boundaries.
    """
    _require(_text(run_id) and str(database) not in ("", ":memory:"), "Use a run ID and local path")
    _require(isinstance(objective, dict), "Supply the objective")
    _fields(objective, "question", "metric", "baseline", "success", "constraints")
    if "metric_bound" in objective:
        _require(finite_number(objective["metric_bound"]), "Supply a finite numeric metric_bound")
    validate_criteria(objective.get("criteria", []))
    _require(type(interactive) is bool, "Expected a boolean interactive")
    _require(type(resume) is bool or resume == "inspect", "Expected a boolean resume or 'inspect'")
    _require(type(search_online) is bool, "Expected a boolean search_online")
    tools = dict(tools)
    _require(
        {"experiment", "measure"}
        <= tools.keys()
        <= {"search", "verification", "pilot", "experiment", "measure", "diagnostic"},
        "Register experiment and measure, optionally search, verification, pilot and diagnostic",
    )
    _require(
        all(callable(f) for f in (policy, screen, audit, *tools.values()))
        and (confirm is None or callable(confirm)),
        "Invalid callback",
    )
    _require(audit not in (policy, screen), "Supply an independent audit callback")
    _require(type(audit_rate) in (float, int) and 0 <= audit_rate <= 1, "Invalid audit rate")
    spec = dict(
        objective=json.loads(_evidence_json(objective)),
        tools=sorted(tools),
        search_online=search_online,
        dossiers=True,
        independent_selection=True,
        audit_rate=audit_rate,
        confirm=confirm is not None,
    )
    if interactive:
        spec["interactive"] = True
    return runtime.run(
        database,
        run_id,
        spec,
        policy=policy,
        screen=screen,
        audit=audit,
        tools=tools,
        confirm=confirm,
        pause=pause,
        resume=resume,
    )

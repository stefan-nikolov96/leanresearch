"""Public entry points for the reviewed research workflow."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from contextvars import Context
import json
from pathlib import Path
from typing import Callable, Iterable, Literal, Mapping

from . import checkpoints, runtime
from .dossier import _text, require as _require
from .journal import _evidence_json
from .requirements import required_tools, study_objective


_INHERIT = object()


def run_reviewed(
    database: str | Path,
    run_id: str,
    *,
    prompt: str | None = None,
    independent: Callable[[str, dict], dict] | None = None,
    problem: dict | None = None,
    objective: dict | None = None,
    policy: Callable[[str, dict], dict],
    screen: Callable[[str, dict], dict],
    audit: Callable[[str, dict], dict],
    tools: Mapping[str, Callable],
    search_online: bool = True,
    search_attempts: int = 1,
    search_concurrency: int | None = None,
    exploration_concurrency: int | None = None,
    confirm: Callable[[dict], dict] | None = None,
    audit_rate: float = 0.1,
    interactive: bool = False,
    pause: bool = False,
    resume: bool | Literal["inspect"] = False,
) -> dict:
    """Run a reviewed study until the policy finishes or a callback fails.

    Supply a raw prompt, a problem or an existing workflow objective. A prompt
    may pause for a user answer. Dispatch independent ideas to a fresh actor. Only a confirmed
    recommendation yields a solution in the host result.

    The policy handles reconnaissance, discovery, prioritization, formalization, design
    and (only on challenge) argumentation. A discover request can query Lean Finder.
    Set search_online=False for local snapshots or supply a trusted search(query) tool.
    Increase search_attempts only when repeated lookup is safe.
    Run up to two built-in searches concurrently. Registered search tools
    run serially unless search_concurrency is set explicitly.
    Set exploration_concurrency to let priority decisions request comparisons.
    Supply a distinct audit callback that runs in a fresh context. The sampling
    rate applies only to routine screens. Every nomination needs an audit.
    With interactive=True a malformed review pauses with a pending_review.
    Use resume="inspect" to read it or resume=True to call the same reviewer
    with the unchanged view at the same step.
    Reviewers receive a stage and a projected view. Experiment and verification
    take keyword inputs. Other tools receive
    the current dossier view. See docs/reviewed.md for the contracts and recovery boundaries.
    """
    _require(type(resume) is bool or resume == "inspect", "Expected a boolean resume or 'inspect'")
    _require(all(callable(f) for f in (policy, screen, audit)), "Invalid callback")
    study = Study(
        database,
        run_id,
        prompt=prompt,
        independent=independent,
        problem=problem,
        objective=objective,
        policy=policy,
        screen=screen,
        audit=audit,
        tools=tools,
        search_online=search_online,
        search_attempts=search_attempts,
        search_concurrency=search_concurrency,
        exploration_concurrency=exploration_concurrency,
        confirm=confirm,
        audit_rate=audit_rate,
        interactive=interactive,
        pause=pause,
    )
    return study._run(resume)


class Study:
    """A single-writer investigation. Omit a decision callback to dispatch it externally."""

    def __init__(
        self,
        database: str | Path,
        run_id: str,
        *,
        prompt: str | None = None,
        independent: Callable | None = None,
        problem: dict | None = None,
        objective: dict | None = None,
        tools: Mapping[str, Callable],
        policy: Callable | None = None,
        screen: Callable | None = None,
        audit: Callable | None = None,
        search_online: bool = True,
        search_attempts: int = 1,
        search_concurrency: int | None = None,
        exploration_concurrency: int | None = None,
        confirm: Callable | None = None,
        research_only: bool = False,
        audit_rate: float = 0.1,
        interactive: bool = False,
        pause: bool = False,
    ):
        _require(
            _text(run_id) and str(database) not in ("", ":memory:"), "Use a run ID and local path"
        )
        if prompt is None:
            _require(independent is None, "Independent discovery requires a prompt")
            objective = study_objective(problem, objective)
        else:
            _require(
                _text(prompt) and problem is None and objective is None,
                "Supply a nonempty prompt alone",
            )
            _require(
                independent is None or independent not in (policy, screen, audit),
                "Supply a separate independent discovery callback",
            )
        _require(type(interactive) is bool, "Expected a boolean interactive")
        _require(type(search_online) is bool, "Expected a boolean search_online")
        _require(
            type(search_attempts) is int and search_attempts > 0,
            "Expected a positive integer search_attempts",
        )
        tools = dict(tools)
        required = required_tools(objective) if prompt is None else set()
        allowed = {
            "search",
            "verification",
            "pilot",
            "experiment",
            "measure",
            "diagnostic",
            "counterexperiment",
        }
        _require(
            required <= tools.keys() <= allowed,
            f"Expected registered tools including {sorted(required)}",
        )
        _require(
            all(f is None or callable(f) for f in (policy, screen, audit, confirm, independent))
            and all(callable(f) for f in tools.values()),
            "Invalid callback",
        )
        _require(
            audit is None or audit not in (policy, screen), "Supply an independent audit callback"
        )
        _require(type(audit_rate) in (float, int) and 0 <= audit_rate <= 1, "Invalid audit rate")
        spec = dict(
            tools=sorted(tools),
            search_online=search_online,
            dossiers=True,
            independent_selection=True,
            audit_rate=audit_rate,
            confirm=confirm is not None,
        )
        if research_only:
            _require(confirm is None, "A research handoff cannot use confirmation data")
            spec["research_only"] = True
        if interactive:
            spec["interactive"] = True
        if search_attempts > 1:
            spec["search_attempts"] = search_attempts
        if search_concurrency is not None:
            _require(
                type(search_concurrency) is int and search_concurrency > 0,
                "Expected a positive integer search_concurrency",
            )
            spec["search_concurrency"] = search_concurrency
        if exploration_concurrency is not None:
            _require(
                type(exploration_concurrency) is int and exploration_concurrency > 0,
                "Expected a positive integer exploration_concurrency",
            )
            spec["exploration_concurrency"] = exploration_concurrency
        self._actors = dict(policy=policy, screen=screen, audit=audit)
        if prompt is None:
            spec["objective"] = json.loads(_evidence_json(objective))
        else:
            spec["prompt"] = prompt
            self._actors["independent"] = independent
        external = [role for role, callback in self._actors.items() if callback is None]
        if external:
            spec["external"] = external
        self._database, self._run_id = database, run_id
        self._spec, self._tools = spec, tools
        self._confirm, self._pause = confirm, pause

    def _run(self, resume, submission=None):
        while True:
            result = runtime.run(
                self._database,
                self._run_id,
                self._spec,
                actors=self._actors,
                tools=self._tools,
                confirm=self._confirm,
                pause=self._pause,
                resume=resume,
                submission=submission,
            )
            if "exploration" not in result or resume == "inspect":
                return result
            names = checkpoints.prepare_exploration(self._database, self._run_id, self._spec)
            children = [self._child(name, _INHERIT) for name in names]
            branches = run_branches(children, max_concurrency=self._spec["exploration_concurrency"])
            if any(row["status"] in ("paused", "interrupted") for row in branches.values()):
                return dict(result, status="paused", branches=branches)
            checkpoints.aggregate(self._database, self._run_id, self._spec, names, automatic=True)
            resume, submission = True, None

    def start(self) -> dict:
        """Run a new investigation until a handoff, confirmation pause or completion."""
        return self._run(False)

    def pending(self) -> dict | None:
        """Read only the open actor packet, without executing any work."""
        return self._run("inspect").get("pending")

    def submit(self, request_id: str, response: dict, *, execution_ms: float | None = None) -> dict:
        """Answer this exact request and advance to the next boundary."""
        _require(_text(request_id), "Supply the pending request ID")
        reply = json.loads(_evidence_json(response))
        return self._run(True, dict(id=request_id, result=reply, execution_ms=execution_ms))

    def resume(self) -> dict:
        """Recover committed work or continue a confirmation pause. Leave open requests alone."""
        return self._run(True)

    def history(self) -> list[dict]:
        """List saved checkpoints in chronological order without executing callbacks."""
        return checkpoints.history(self._database, self._run_id, self._spec)

    def inspect(self, checkpoint_id: str) -> dict:
        """Read the host's state and evidence summaries as of the selected checkpoint."""
        return checkpoints.inspect(self._database, self._run_id, self._spec, checkpoint_id)

    def aggregate(self, branch_ids: Iterable[str]) -> dict:
        """Attach reviewed child measurements at a live discovery or priority decision.

        Read the saved children by ID, then resume with the new facts. An external
        policy receives a replacement request at the same step.
        """
        _require(not isinstance(branch_ids, str), "Supply a collection of branch IDs")
        names = list(branch_ids)
        _require(names and all(map(_text, names)), "Supply branch IDs")
        _require(len(names) == len(set(names)), "Duplicate branch run ID")
        checkpoints.aggregate(self._database, self._run_id, self._spec, sorted(names))
        return self.resume()

    def fork(self, checkpoint_id: str, run_id: str, *, policy=_INHERIT) -> Study:
        """Seed a separate exploratory study. Call its resume() to take the next decision.

        Inherit the policy by default, supply an alternate callback, or use None for
        external decisions. The branch never inherits a confirmation evaluator.
        """
        child = self._child(run_id, policy)
        checkpoints.fork(
            self._database, self._run_id, self._spec, checkpoint_id, run_id, child._spec
        )
        return child

    def _child(self, run_id, policy):
        spec = self._spec
        return Study(
            self._database,
            run_id,
            prompt=spec.get("prompt"),
            objective=spec.get("objective"),
            independent=self._actors.get("independent"),
            tools=self._tools,
            policy=self._actors["policy"] if policy is _INHERIT else policy,
            screen=self._actors["screen"],
            audit=self._actors["audit"],
            audit_rate=spec["audit_rate"],
            research_only=spec.get("research_only", False),
            interactive=spec.get("interactive", False),
            search_online=spec["search_online"],
            search_attempts=spec.get("search_attempts", 1),
            search_concurrency=spec.get("search_concurrency"),
        )


def run_branches(branches: Iterable[Study], *, max_concurrency: int = 2) -> dict[str, dict]:
    """Advance sibling studies independently and return host results in input order.

    Each child owns its checkpoint and can be reopened after a crash. Open
    requests and reviewer corrections stay paused. Use thread-safe callbacks,
    or set max_concurrency=1 for tools bound to the calling thread.
    """
    _require(
        type(max_concurrency) is int and max_concurrency > 0,
        "Expected a positive integer max_concurrency",
    )
    children = list(branches)
    _require(children and all(isinstance(s, Study) for s in children), "Supply branch studies")
    specs = {child._run_id: child._spec for child in children}
    _require(len(specs) == len(children), "Duplicate branch run ID")
    database = Path(children[0]._database).resolve()
    _require(
        all(Path(s._database).resolve() == database for s in children),
        "Branches must use the same database",
    )
    checkpoints.check_siblings(database, specs)

    def advance(child):
        try:
            # Keep the caller's LangGraph execution context out of each child.
            return Context().run(child._run, "branch")
        except Exception as exc:
            # Callback outcomes already belong to the child. An infrastructure
            # failure must leave the other branches free to finish.
            return dict(status="interrupted", reason=f"{type(exc).__name__}: {exc}")

    if max_concurrency == 1:
        return {child._run_id: advance(child) for child in children}
    with ThreadPoolExecutor(max_workers=max_concurrency) as pool:
        jobs = {child._run_id: pool.submit(advance, child) for child in children}
        return {name: job.result() for name, job in jobs.items()}

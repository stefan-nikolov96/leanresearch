"""Agent-directed operations in a managed workspace. No graph or model required."""

from __future__ import annotations

from contextlib import contextmanager
from copy import deepcopy
from functools import partial
from hashlib import sha256
import inspect
import json
from time import monotonic
from uuid import uuid4

import z3

from . import discovery, evidence, verification
from .config import data_root
from .journal import Journal, _evidence_json
from .projects import _text
from .workspace import _RunFiles


def open(project, investigation, *, question=None, datasets=(), run_id="main", root=None):
    """Start with a question or reopen the same investigation and run by name."""
    if question is not None:
        _text(question, "question")
    inputs = dict(prompt=question, problem=None, datasets=list(datasets))
    study = Research(data_root(root), project, investigation, run_id, inputs, {}, {})
    with study._session("open" if question is not None else "resume") as session:
        study.question = session.question
    return study


def _json(value):
    """Detach both inputs and results, including exact fractions and solver records."""
    return json.loads(_evidence_json(value))


def _implementation(fn):
    """Fingerprint visible source without copying code, secrets or closure data."""
    if not callable(fn):
        raise TypeError("Expected a callable")
    if isinstance(fn, partial):
        bound = _evidence_json([fn.args, fn.keywords]).encode()
        return dict(partial=_implementation(fn.func), bound_sha256=sha256(bound).hexdigest())
    target = fn if inspect.isroutine(fn) or inspect.isclass(fn) else type(fn)
    info = dict(module=getattr(target, "__module__", None), name=target.__qualname__)
    try:
        info["sha256"] = sha256(inspect.getsource(target).encode()).hexdigest()
    except (OSError, TypeError):
        pass
    return info


class _Session:
    """One writer holds the workspace lock across dispatch and recording."""

    def __init__(self, path, record, linked):
        self.journal = Journal(path)
        self.run_id = record["run_id"]
        self.question = record["prompt"]
        identity = {k: record[k] for k in ("project", "investigation", "prompt", "digests")}
        rows = self.journal.entries(self.run_id)
        if not rows and not linked:
            self.journal.record(self.run_id, "tools", self.question, identity)
        elif not rows or rows[0]["kind"] != "tools" or rows[0]["data"] != identity:
            raise ValueError("Incompatible tool journal")
        self.records = self.read_records(rows)

    def read_records(self, rows=None):
        if rows is None:
            rows = self.journal.entries(self.run_id)
        return {row["label"]: row["data"] for row in rows[1:]}

    def review_packet(self, target):
        return evidence.review_packet(self.question, list(self.records.values()), target)

    def request(self, kind, inputs, sources, key):
        if not isinstance(sources, (list, tuple)) or not all(
            isinstance(ref, str) and self.records.get(ref, {}).get("status") == "ok"
            for ref in sources
        ):
            raise ValueError("Cite successful operation IDs from this run")
        name = uuid4().hex if key is None else _text(key, "operation key")
        request = dict(id=name, kind=kind, inputs=_json(inputs), sources=list(sources))
        if name in self.records:
            prior = self.records[name]
            if _evidence_json(request) != _evidence_json({k: prior[k] for k in request}):
                raise ValueError("This key already identifies a different request")
            if prior["status"] != "ok":
                raise ValueError("Inspect the unfinished or failed call and retry with a new key")
            return prior
        return request

    def call(self, kind, inputs, execute, sources, key):
        request = self.request(kind, inputs, sources, key)
        if request["id"] in self.records:
            return request
        row = dict(request, status="running", elapsed_ms=None, result=None)
        self.journal.record(self.run_id, "started", request["id"], row)
        start = monotonic()
        try:
            result = _json(execute(deepcopy(request["inputs"])))
        except Exception as exc:
            self._finish(row, start, status="error", error=f"{type(exc).__name__}: {exc}")
            raise
        return self._finish(row, start, status="ok", result=result)

    def _finish(self, row, start, **updates):
        elapsed = (monotonic() - start) * 1000
        row.update(updates, elapsed_ms=elapsed)
        row["timing"] = dict(
            external=False, turnaround_ms=elapsed, execution_ms=elapsed, waiting_ms=0
        )
        self.journal.record(self.run_id, row["kind"], row["id"], row)
        return row


class Research(_RunFiles):
    """Invoke only the tools needed for the next decision."""

    workflow = "tools"

    def _prepare(self, record):
        return None, {}

    @contextmanager
    def _session(self, action="resume"):
        with self._active(action) as (_, record, linked):
            session = _Session(self._database, record, linked)
            if not linked:
                self._link_journal()
            yield session

    def entries(self):
        """One record per call, including failures and work interrupted before commit."""
        with self._session() as session:
            return list(session.records.values())

    def discover(self, query, *, online=True, propose=None, sources=(), key=None):
        """Find mathematical leads. Optionally have a host turn them into hypotheses."""
        if type(online) is not bool:
            raise ValueError("Expected boolean online")

        def search(inputs):
            answer = discovery.managed_search(
                inputs["query"],
                library=self._root / "library",
                archive=self.path / "library",
                online=online,
            )
            if propose is None:
                return answer
            return dict(search=answer, hypotheses=propose(_json(answer)))

        inputs = dict(
            query=query,
            online=online,
            propose=_implementation(propose) if propose is not None else None,
        )
        with self._session() as session:
            return session.call("search", inputs, search, sources, key)

    def hypothesis(self, idea, *, prediction, sources=(), key=None):
        """Save a prediction when it becomes worth tracking."""
        inputs = dict(idea=_text(idea, "idea"), prediction=_text(prediction, "prediction"))
        with self._session() as session:
            return session.call("hypothesis", inputs, lambda item: item, sources, key)

    def verify(self, premises, claim, *, mode="prove", timeout_ms=3000, sources=(), key=None):
        """Check exact Z3 formulas and save the complete replayable Check."""
        premises = tuple(premises)
        if not all(isinstance(t, z3.BoolRef) and t.ctx == claim.ctx for t in (claim, *premises)):
            raise TypeError("Pass Z3 formulas from one context")
        solver = z3.Solver(ctx=claim.ctx)
        solver.add(*premises)
        solver.add(claim)
        inputs = dict(formulas=solver.sexpr(), mode=mode, timeout_ms=timeout_ms)

        def solve(_):
            return verification.check(premises, claim, mode=mode, timeout_ms=timeout_ms)

        with self._session() as session:
            return session.call("verification", inputs, solve, sources, key)

    def experiment(self, candidate, *, run, sources=(), key=None):
        """Run one trusted host evaluator on a detached JSON candidate."""
        inputs = dict(candidate=candidate, evaluator=_implementation(run))
        with self._session() as session:
            return session.call("experiment", inputs, lambda x: run(x["candidate"]), sources, key)

    def explore(self, candidates, *, run, key, budget, parallelism=2, sources=()):
        """Run independent experiments with an attempt cap and durable LangGraph recovery."""
        from .exploration import explore

        with self._session() as session:
            return explore(
                session,
                _json(candidates),
                run,
                _implementation(run),
                sources,
                key,
                budget,
                parallelism,
            )

    def dossier(self, target=None):
        """Show linked evidence and follow-ups, or every call in this run."""
        return evidence.dossier(self.entries(), target)

    def compare(self, ids, *, analyze=False, directions=None):
        """Read measurements in order or analyze against the first ID with min/max directions."""
        return evidence.compare(self.entries(), ids, analyze=analyze, directions=directions)

    def review_packet(self, target):
        """Give a fresh reviewer only the question, target and supporting evidence."""
        with self._session() as session:
            return session.review_packet(target)

    def challenge(self, target, *, reviewer, key=None):
        """Request a critique from a host-supplied reviewer. No built-in model."""
        with self._session() as session:
            packet = session.review_packet(target)

            def review(_):
                reply = reviewer(packet)
                if not isinstance(reply, dict) or not reply:
                    raise ValueError("Expected a review object with substantive feedback")
                return reply

            inputs = dict(target=target, reviewer=_implementation(reviewer))
            return session.call("challenge", inputs, review, [target], key)

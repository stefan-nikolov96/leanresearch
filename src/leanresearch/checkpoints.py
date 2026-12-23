"""Read historical study states and seed independent development branches."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3

from . import context, findings, graph, journal, protocol
from .dossier import _text, require, verification_step
from .requirements import objective_for
from .solution import proposal, research_handoff

_DECISIONS = {"discover", "prioritize", "formalize", "design", "argue", "screen", "audit"}


def _inactive(*args):
    raise RuntimeError("Checkpoint operations cannot execute research callbacks")


@contextmanager
def _open(database, spec=None, *, run_id=None, writing=False):
    require(Path(database).is_file(), "Missing saved investigation")
    mode = "rw" if writing else "ro"
    uri = f"{Path(database).resolve().as_uri()}?mode={mode}"
    with closing(sqlite3.connect(uri, uri=True, check_same_thread=False)) as db:
        # Saver setup would otherwise initialize an unrelated SQLite file.
        require(
            db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='checkpoints'"
            ).fetchone(),
            "Missing saved investigation",
        )
        if spec is None:
            header = journal.read_entries(db, run_id, 1)
            require(header and header[0]["kind"] == "research", "Missing saved investigation")
            spec = header[0]["data"]
            require(isinstance(spec, dict) and "tools" in spec, "Missing study settings")
        builder, saver = graph.build(spec, [], _inactive, _inactive, protocol.PHASES, None)

        class SnapshotSaver(saver):
            # The default saver commits on each cursor close, even inside BEGIN.
            # Let the outer connection commit the seed and evidence together.
            def cursor(self, transaction=True):
                return super().cursor(transaction=False)

        store = SnapshotSaver(db)
        store.setup()
        with db:
            db.execute("BEGIN IMMEDIATE" if writing else "BEGIN")
            yield builder.compile(checkpointer=store), db


def _config(run_id, **options):
    return {"configurable": {"thread_id": run_id, **options}}


def check_siblings(database, specs):
    """Validate all run identities before any worker can execute an experiment."""
    origin = None
    with _open(database, next(iter(specs.values()))) as (app, db):
        for run_id, spec in specs.items():
            state = app.get_state(_config(run_id)).values
            graph.check_spec(state, spec)
            header = journal.read_entries(db, run_id, 1)
            require(
                header and header[0]["kind"] == "research" and header[0]["data"] == state["spec"],
                "Missing or incompatible branch evidence",
            )
            source = state["spec"].get("origin")
            require(source and not spec["confirm"], "Only exploratory branches can run together")
            require(origin is None or origin == source, "Branches must share the same checkpoint")
            origin = source


def _point(snapshot):
    state = snapshot.values
    node = snapshot.next[0] if snapshot.next else None
    return dict(
        id=snapshot.config["configurable"]["checkpoint_id"],
        created_at=snapshot.created_at,
        callbacks=state["callbacks"],
        active=state["active"],
        stage=state["stage"],
        next=node,
        status=state["status"],
        forkable=node in _DECISIONS and node == state["phase"] and "review_attempts" not in state,
    )


def _export(database, run_id, status, project):
    with _open(database, run_id=run_id) as (app, db):
        saved = app.get_state(_config(run_id))
        require(saved.values, "Missing saved investigation")
        if saved.next or saved.tasks or saved.values["status"] != status:
            return None
        return project(run_id, saved.values, journal.read_entries(db, run_id))


def solution(database, run_id):
    """Read the latest confirmed proposal without callbacks or journal writes."""
    return _export(database, run_id, "recommended", proposal)


def handoff(database, run_id):
    """Read a frozen research handoff without executing its prototypes."""
    return _export(database, run_id, "handoff", research_handoff)


def history(database, run_id, spec):
    with _open(database, spec) as (app, _):
        points = []
        for snapshot in app.get_state_history(_config(run_id)):
            if not snapshot.values:  # Skip the initial input before the first graph step.
                continue
            graph.check_spec(snapshot.values, spec)
            points.append(_point(snapshot))
        require(points, "Missing saved investigation")
        return points[::-1]


def _read(app, db, run_id, spec, checkpoint_id):
    require(_text(checkpoint_id), "Supply a checkpoint ID")
    # Pin an exact ID. A latest-state read can incorporate pending task writes.
    snapshot = app.get_state(_config(run_id, checkpoint_id=checkpoint_id))
    graph.check_spec(snapshot.values, spec)
    point = _point(snapshot)
    require(point["id"] == checkpoint_id, "Unknown checkpoint ID")
    state = snapshot.values
    count = point["callbacks"]
    entries = journal.read_entries(db, run_id, count + 1)
    _check_evidence(state, entries)
    return point, state, entries


def _check_evidence(state, entries):
    require(
        len(entries) == state["callbacks"] + 1
        and entries[0]["kind"] == "research"
        and entries[0]["data"] == state["spec"]
        and all(
            row["kind"] in protocol.PHASES and row["data"].get("step") == step
            for step, row in enumerate(entries[1:], 1)
        ),
        "Missing or incompatible checkpoint evidence",
    )


def inspect(database, run_id, spec, checkpoint_id):
    with _open(database, spec) as (app, db):
        point, state, entries = _read(app, db, run_id, spec, checkpoint_id)
        # Exclude tasks, interrupts and the sealed confirmation record, which
        # can contain information from after the selected decision.
        result = dict(state, checkpoint=point, confirmation=None)
        if "exploration" in state:
            result["branch_ids"] = list(_assignments(point, state))
        if point["forkable"]:
            result["view"] = context.build_view(state, entries)
        return context.describe(result, entries)


def _seed(app, target, state, previous):
    # Run only the previous node's routing writer. Refresh any interrupted
    # decision so that a reply for its old inputs can no longer be accepted.
    require(previous["data"].get("next") == state["phase"], "Incompatible decision evidence")
    config = app.update_state(target, state, as_node=previous["kind"])
    seeded = app.get_state(config)
    require(
        seeded.values == state and seeded.next == (state["phase"],) and not seeded.interrupts,
        "Could not preserve the saved decision",
    )


def fork(database, run_id, spec, checkpoint_id, child_id, child_spec):
    with _open(database, spec, writing=True) as (app, db):
        point, state, entries = _read(app, db, run_id, spec, checkpoint_id)
        require(point["forkable"], "Choose a research decision before a response")
        target = _config(child_id)
        require(
            not app.get_state(target).config.get("configurable", {}).get("checkpoint_id"),
            "Run ID already exists",
        )
        origin = _origin(run_id, point, state)
        child = dict(state, spec=dict(child_spec, origin=origin), pause=False)
        journal.copy_prefix(db, run_id, child_id, child["spec"], point["callbacks"])
        _seed(app, target, child, entries[-1])


def _origin(run_id, point, state):
    return dict(
        run_id=run_id,
        checkpoint_id=point["id"],
        callbacks=point["callbacks"],
        root_run_id=state["spec"].get("origin", {}).get("root_run_id", run_id),
    )


def _assignments(point, state):
    require(state.get("exploration") and point["next"] is None, "No pending exploration")
    return graph.assignments(point["id"], state["exploration"])


def prepare_exploration(database, run_id, spec):
    """Seed the entire comparison atomically or reopen the same saved children."""
    with _open(database, spec, writing=True) as (app, db):
        current = app.get_state(_config(run_id))
        state = current.values
        graph.check_spec(state, spec)
        point = _point(current)
        entries = journal.read_entries(db, run_id)
        _check_evidence(state, entries)
        assignments = _assignments(point, state)
        child_spec = dict(spec, confirm=False, origin=_origin(run_id, point, state))
        del child_spec["exploration_concurrency"]
        for name, choice in assignments.items():
            target = _config(name)
            saved = app.get_state(target)
            if saved.values:
                require(
                    saved.values["spec"] == child_spec
                    and saved.values.get("target") == choice["next"],
                    "Conflicting exploration branch",
                )
                continue
            child = dict(
                state,
                spec=child_spec,
                pause=False,
                status="searching",
                target=choice["next"],
                assignment=choice,
                shortlist=[],
            )
            del child["exploration"]
            journal.copy_prefix(db, run_id, name, child_spec, point["callbacks"])
            _seed(app, target, child, entries[-1])
        return list(assignments)


def aggregate(database, run_id, spec, branch_ids, *, automatic=False):
    """Validate all sources and replace the live decision in one transaction."""
    with _open(database, spec, writing=True) as (app, db):
        target = _config(run_id)
        current = app.get_state(target)
        state = current.values
        graph.check_spec(state, spec)
        point = _point(current)
        if automatic:
            assignments = _assignments(point, state)
            require(list(assignments) == branch_ids, "Exploration changed before collection")
        else:
            require(not graph.interrupted_submission(current), "Resume before importing evidence")
            require(
                point["forkable"] and point["next"] in ("discover", "prioritize"),
                "Aggregate at a live discovery or prioritization decision",
            )
        entries = journal.read_entries(db, run_id)
        _check_evidence(state, entries)  # Reject a committed reply ahead of the checkpoint.
        sources = [item["source"] for item in findings.pending(state).values()]
        forks = {point["id"]} | {source["fork_id"] for source in sources}
        imported = {source["run_id"] for source in sources}
        added = []
        for name in branch_ids:
            snapshot = app.get_state(_config(name))
            child = snapshot.values
            origin = child and child["spec"].get("origin")
            require(
                origin
                and origin["run_id"] == run_id
                and origin["callbacks"] == point["callbacks"]
                and not child["spec"]["confirm"]
                and objective_for(child) == objective_for(state),
                "Expected a child of this decision",
            )
            # A sibling may have forked between two imports, at a refresh that
            # has no imported results of its own yet.
            fork_id = origin["checkpoint_id"]
            if fork_id not in forks:
                previous, _, _ = _read(app, db, run_id, spec, fork_id)
                require(
                    previous["forkable"]
                    and previous["next"] == point["next"]
                    and previous["callbacks"] == point["callbacks"],
                    "Expected a child of this decision",
                )
                forks.add(fork_id)
            require(
                not snapshot.next
                and not snapshot.tasks
                and child["status"]
                in (
                    ("failed", "retained") if automatic else ("unconfirmed", "retained", "handoff")
                ),
                "Finish the branch before aggregating",
            )
            rows = journal.read_entries(db, name)
            _check_evidence(child, rows[:-1])
            require(
                rows[-1]["kind"] == "selection"
                and rows[-1]["data"]
                == {key: child[key] for key in ("nomination", "reason", "status")},
                "Missing or incompatible frozen selection",
            )
            if child["status"] == "handoff":
                research_handoff(name, child, rows)
            if automatic:
                key = assignments[name]["next"]
                require(child.get("target") == key, "Exploration target changed")
                outcome = findings.outcome(child, key, name)
                state.setdefault("explored", {})[key] = outcome
                if outcome["status"] != "completed":
                    # A refutation can steer the parent without supplying a measurement.
                    if "verification" in outcome:
                        verification_step(child["dossiers"][key], rows)
                    continue
            if name not in imported:
                added.extend(findings.collect(state, name, child, rows))
        if automatic:
            del state["exploration"]
            state["status"] = "searching"
        if automatic or added:
            if added:
                findings.attach(state, added)
            _seed(app, target, state, entries[-1])

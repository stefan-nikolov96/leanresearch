"""Read historical study states and seed independent development branches."""

from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3

from . import context, graph, journal, protocol
from .dossier import _text, require

_DECISIONS = {"discover", "prioritize", "formalize", "design", "argue", "screen", "audit"}


def _inactive(*args):
    raise RuntimeError("Checkpoint operations cannot execute research callbacks")


@contextmanager
def _open(database, spec, *, writing=False):
    require(Path(database).is_file(), "Missing saved investigation")
    builder, saver = graph.build(spec, [], _inactive, _inactive, protocol.PHASES, None)

    class SnapshotSaver(saver):
        # The default saver commits on each cursor close, even inside BEGIN.
        # Let the outer connection commit the seed and evidence together.
        def cursor(self, transaction=True):
            return super().cursor(transaction=False)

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
    require(
        len(entries) == count + 1
        and entries[0]["kind"] == "research"
        and entries[0]["data"] == state["spec"]
        and all(
            row["kind"] in protocol.PHASES and row["data"].get("step") == step
            for step, row in enumerate(entries[1:], 1)
        ),
        "Missing or incompatible checkpoint evidence",
    )
    return point, state, entries


def inspect(database, run_id, spec, checkpoint_id):
    with _open(database, spec) as (app, db):
        point, state, entries = _read(app, db, run_id, spec, checkpoint_id)
        # Exclude tasks, interrupts and the sealed confirmation record, which
        # can contain information from after the selected decision.
        result = dict(state, checkpoint=point, confirmation=None)
        if point["forkable"]:
            result["view"] = context.build_view(state, entries)
        return context.describe(result, entries)


def fork(database, run_id, spec, checkpoint_id, child_id, child_spec):
    with _open(database, spec, writing=True) as (app, db):
        point, state, entries = _read(app, db, run_id, spec, checkpoint_id)
        require(point["forkable"], "Choose a research decision before a response")
        target = _config(child_id)
        require(
            not app.get_state(target).config.get("configurable", {}).get("checkpoint_id"),
            "Run ID already exists",
        )
        previous = entries[-1]
        require(previous["data"].get("next") == point["next"], "Incompatible decision evidence")
        origin = dict(
            run_id=run_id,
            checkpoint_id=checkpoint_id,
            callbacks=point["callbacks"],
            root_run_id=state["spec"].get("origin", {}).get("root_run_id", run_id),
        )
        child = dict(state, spec=dict(child_spec, origin=origin), pause=False)
        journal.copy_prefix(db, run_id, child_id, child["spec"], point["callbacks"])
        # Run only the previous node's routing writer. The new thread has no
        # pending writes or live request IDs from the source investigation.
        config = app.update_state(target, child, as_node=previous["kind"])
        seeded = app.get_state(config)
        require(
            seeded.values == child and seeded.next == (point["next"],),
            "Branch did not preserve the saved decision",
        )

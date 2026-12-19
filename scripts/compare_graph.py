"""Compare execution of one fixed offline gauge policy with and without checkpoints."""
from pathlib import Path
from statistics import median
from tempfile import TemporaryDirectory
from time import perf_counter

from examples import gauge_graph
from leanresearch.graph import Finish
from leanresearch.journal import Journal


def direct(database, run):
    """Run the gauge fixture with the same five calls and evidence writes."""
    setup = gauge_graph.task()
    journal = Journal(database)
    state = dict(
        question=setup["question"],
        hypotheses=setup["hypotheses"],
        remaining=setup["budget"],
        history=[],
    )
    journal.record(run, "research", state["question"], state)
    for step in range(1, setup["budget"] + 2):
        choice = setup["decide"](state)
        if isinstance(choice, Finish):
            if choice.nomination is None:
                raise ValueError("Expected the public gauge nomination")
            journal.record(run, "selection", choice.reason, choice)
            result = setup["confirm"](state["history"][choice.nomination - 1])
            journal.record(run, "confirmation", "Frozen experiment", result)
            return
        if not state["remaining"]:
            raise ValueError("Unexpected action beyond budget")
        state["remaining"] -= 1
        if choice.hypotheses is not None:
            state["hypotheses"] = choice.hypotheses
        result = setup["tools"][choice.tool](**choice.inputs)
        journal.record(
            run,
            choice.tool,
            choice.reason,
            dict(
                step=step,
                tool=choice.tool,
                reason=choice.reason,
                inputs=choice.inputs,
                hypotheses=state["hypotheses"],
                result=result,
                error=None,
            ),
        )
        state["history"].append(journal.entries(run)[-1]["data"])


def outcome(database, run):
    events = Journal(database).entries(run)
    return (
        [e["data"] for e in events[1:-2]],
        events[-2]["data"]["nomination"],
        events[-1]["data"],
    )


def compare():
    """Warm both paths once, then alternate order on fresh local SQLite files."""
    paths = [direct, gauge_graph.run]
    samples = {fn: [] for fn in paths}
    for repeat in range(7):
        pair = []
        with TemporaryDirectory() as work:
            for fn in paths:
                db = Path(work) / f"{fn.__name__}.db"
                start = perf_counter()
                fn(db, "fixture")
                seconds = perf_counter() - start
                pair.append(outcome(db, "fixture"))
                if repeat:
                    samples[fn].append(seconds)
            if pair[0] != pair[1]:
                raise ValueError("Tool evidence, nomination or confirmation differed")
        paths.reverse()
    print("Matched tool evidence, nomination and confirmation on the public gauge fixture.")
    for name, fn in [("direct", direct), ("graph", gauge_graph.run)]:
        print(f"{name} median of {len(samples[fn])} warm runs: {median(samples[fn]):.3f} s")


if __name__ == "__main__":
    compare()

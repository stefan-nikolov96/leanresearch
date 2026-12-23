# Agent-directed research

Use the Python interpreter reported by `leanresearch home`. The direct tools need no model credentials or graph. You can start with an experiment, a question about mathematics or a claim. Each call returns a JSON-compatible entry with an ID, inputs, source IDs, result, status and elapsed time.

## Run a small comparison

This offline example checks a simple forecast on the same observations as persistence. It uses the configured [data root](projects.md). Use a temporary `root=` for practice.

```python
from leanresearch import research
from leanresearch.experiments import backtest

study = research.open("sensors", "trend", question="Does extrapolation reduce error?")
idea = study.hypothesis("Readings drift", prediction="One more step beats persistence")

def measure(candidate):
    rules = {
        "persistence": lambda w: w[-1],
        "forecast": lambda w: w[-1] + candidate["gain"] * (w[-1] - w[-2]),
    }
    fit = backtest({"gauge": [1, 2, 4, 5, 6]}, rules, history=2)
    return {"mae": fit.scores["forecast"].mae, "data": fit.fingerprint}

baseline = study.experiment({"gain": 0}, run=measure)
trial = study.experiment({"gain": 1}, run=measure, sources=[idea["id"]])
print(baseline["result"]["mae"], trial["result"]["mae"])
```

The example is illustrative. A development win alone cannot confirm a proposal. For a real comparison, fix the metric and conditions, register [dataset snapshots](projects.md#capture-inputs-and-follow-up) and pass their IDs in `datasets`. The caller supplies and isolates trusted evaluators, including any external services. They receive a detached JSON candidate. Return compact measurements and references to large artifacts saved under `study.path`. Keep checked deliverables in `study.results`.

## Search and verify when useful

`study.discover(query)` retrieves Lean Finder declarations and pins the exact response. Send only public mathematics. Use `online=False` for cached results only. Cite relevant declarations and check their premises. For local generation, pass `propose=fn` to receive the search dictionary in your own function. Its output appears in `result["hypotheses"]` alongside `result["search"]`. Without a callback the search result itself is returned. The library never starts an agent.

```python
import z3

x = z3.Real("x")
proof = study.verify([x >= 0, x <= 1], x < 1)
print(proof["result"]["status"], proof["result"]["witness"])
```

The witness at 1 refutes the strict inequality. An operation with status `ok` can report a refutation, an inconsistent premise, an unknown answer or an experimental loss. Inspect the result. Solver evidence supports the exact encoding only.

## Recovery and evidence

Reopen with `research.open("sensors", "trend")` and inspect `study.entries()`. Supply `run_id` for a separate attempt. The question and snapshots stay fixed, and a reviewed workflow B run keeps its original interface. Use one writer per run. Callbacks should not open another operation on that same run.

By default, every invocation gets a fresh ID. For an operation you might retry, choose a stable `key`. Reusing the key returns the successful record without executing again. Changed inputs, order of sources or visible evaluator identity are rejected. The journal captures callable names and source hashes when available. Put all behavior-changing settings, code revisions, data versions and seeds in the request. Captured state, imports and opaque callables cannot be checked automatically.

The journal records the request before dispatch. Ordinary exceptions are recorded and re-raised. A process stop can leave a `running` entry. Check for external side effects before deliberately trying a new key. Use idempotent jobs. Only successful operations in this run may be sources. The journal is local trusted evidence and should stay private.

## Dossiers, comparisons and independent challenges

```python
print(study.compare([baseline["id"], trial["id"]]))
print(study.dossier(idea["id"]))
packet = study.review_packet(trial["id"])
```

Dossiers follow explicit sources and downstream work. If two trials only share a source, inspecting one trial leaves the other out. Omit the target for the full run. Comparisons show successful experiment calls in the requested order. Check that the metric, sample and conditions actually match. Reading and comparing never reruns a program or counts as new experimental evidence.

```sh
leanresearch dossier sensors trend
leanresearch dossier sensors trend --target ENTRY_ID --run main
```

Use a challenge when another perspective could change the decision. Pass a trusted callable to `study.challenge(trial["id"], reviewer=reviewer)`. It receives the packet and returns a nonempty JSON object. The packet excludes unrelated work, later decisions and earlier challenge records. Inspect free text for leaked verdicts or private details. Host the reviewer in a separate context and give it access only to approved inputs. The toolkit cannot establish independence by inspecting a reply.

For an asynchronous reviewer, first send the packet through the authorized host. When the response comes back, provide a callback that reads that actual response. Keep the same target ID. If no independent reviewer is available, state the limitation. Reviews add linked evidence and leave the next decision with the agent.

## Optional parallel exploration

Install the optional dependency with `python -m pip install -e '.[langgraph]'` in the checkout. Use this tool when you already have independent, expensive experiments and want bounded parallel execution with restart support. For quick tests, direct calls usually have less overhead.

```python
batch = study.explore(
    [{"gain": 0.25}, {"gain": 0.5}, {"gain": 0.75}],
    run=measure,
    key="shrinkage",
    budget=4,
    parallelism=2,
)
print(study.compare([row["id"] for row in batch]))
```

This authorizes three evaluations and leaves room for one retry. The budget counts evaluator starts across invocations, including failures and interruptions. It limits attempts only. Supply your own time, resource and isolation limits. The host chooses the candidates and provides a thread-safe, idempotent evaluator. It receives one detached candidate per call. Don't reenter the same study from the evaluator. Save large outputs under separate paths per candidate.

On a failure the call raises. Check `study.dossier("shrinkage")` for progress and any incomplete work. Calling `explore` again with the same request authorizes another attempt for unfinished work. A process may have stopped after an external side effect but before its result was committed. Reconcile such work first. Each attempt stays visible. Recovery refuses to start if the remaining budget cannot cover all unfinished slots. Completed results remain available individually.

Reuse the same ordered candidates, key, evaluator, budget and shared sources after reopening. You can adjust parallelism. Keep the candidate list in your script. The plan stores its digest and each started job records its own inputs. The result is a list of ordinary experiment entries in input order. LangGraph schedules this one batch and persists its checkpoints in the study database. The agent chooses what to do next.

# Agent-directed research

Use the Python interpreter reported by `leanresearch home`. The base package needs no model credentials or graph. The [skill](../skills/leanresearch/SKILL.md) points to worked examples as questions arise.

## Standalone tools

Use `from leanresearch import finder, reasoning, memory` to access the following operations without starting an investigation.

- [Lean Finder](../skills/leanresearch/references/lean-finder.md) groups declarations from `finder.find(*questions)`. Call `.compact()` for previews, `.expand(name)` for exact types and ranked sources, or `.related(name)` for syntactic references and co-hits. A cache miss sends the query to a public service. Use public mathematics only. `finder.history(terms)` uses local words or an exact name, even in a later session. Omit terms to browse recent searches.
- [Z3](../skills/leanresearch/references/z3.md) answers `prove`, `counterexample`, `equivalent`, `feasible`, `unsat_core` and `optimize`. Give each free constant a distinct name. Use `.status` and check any witness against the real problem.
- [Research memory](../skills/leanresearch/references/research-memory.md) searches the selected project's registered findings, curated lessons and completed direct-run hypotheses, experiments and solver checks with `memory.recall(project, query)`. Name additional authorized projects in `include_projects`. Use `source="lesson"` to retrieve only curated wins and mistakes.

Try these local queries from a full checkout. The first two use the practice library. The others use only the configured private project.

```sh
leanresearch --root benchmarks/gauge find --offline "Triangle inequality for the absolute value of a sum of two real numbers."
leanresearch --root benchmarks/gauge history AbsoluteValue.add_le --expand
leanresearch recall sensors "capacity boundary"
leanresearch recall sensors "counterexample" --source verification
```

Recall ranks words locally using BM25, preserving catalog order on ties. It reads current records on demand and writes no index. Filter by `lesson`, `finding`, `hypothesis`, `experiment` or `verification`. The `source` on each hit identifies the original record. Follow `entry_id` with `leanresearch dossier PROJECT INVESTIGATION --run RUN --target ENTRY_ID`. For a finding, inspect the cited path relative to the investigation's `work/` directory. The catalog checks references and registered datasets. Artifact contents are neither searched nor authenticated. Reviewed studies contribute registered findings only.

Only `memory.remember(study, entry_id, ...)` curates a lesson and pins its cited evidence. Check each hit's kind and assumptions. A recorded prediction can still be untested. A completed solver check can refute the claim. Keep protected projects outside the search scope for blind evaluation.

Standalone calls create no study journal. Search responses persist in the configured library. For reproducible work call the journaled methods below. For instance `study.experiment(settings, run=solve)` can save a `reasoning.optimize` result returned by your `solve(settings)` function. Include the domain and objective in the settings. Each returns a JSON-compatible entry with an ID, inputs, source IDs, result, status and elapsed time.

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

Reopen with `research.open("sensors", "trend")` and inspect `study.entries()`. Supply `run_id` for a separate attempt. The question and snapshots stay fixed, and a reviewed run keeps its original interface. Use one writer per run. Callbacks should not open another operation on that same run.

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

## Analyze saved experiments

The first ID sets the baseline. Use the IDs from the [small comparison](#run-a-small-comparison) or from an experiment hit in the same run.

```python
report = study.compare([baseline["id"], trial["id"]], analyze=True, directions={"mae": "min"})
print(report["comparisons"][0])
```

```sh
leanresearch compare sensors trend BASE_ID TRIAL_ID --analyze --minimize mae
```

By default both interfaces return the saved rows. Analysis keeps the rows and reports changes to candidate settings, signed metric differences and percentages relative to the absolute baseline. A zero baseline gives a null percentage. Only explicitly directed metrics can form a tradeoff. Repeat `--minimize` or `--maximize` for additional metrics.

Return numbers as a scalar (`value`), as named fields or under `metrics`. For a full backtest, select the rule and expose its numeric scores as in the example above. Include `dataset` or `fingerprint`, `split`, `objective` and sample counts where available. Unknown conditions produce warnings. Changed conditions, including a different evaluator, allow raw arithmetic only. `sensitivity` lists observed pairs differing in one scalar setting, including pairs away from the baseline. Check the warnings and the underlying design before drawing conclusions about causation.

For a mean, optionally record `{"metrics": {"mae": 3}, "observations": {"mae": {"a": 6, "b": 3, "c": 0}}}`. When both sides have the same case IDs and reproduce their reported means, `paired.leave_one_out` identifies removals that reverse the ranking or turn it into a tie. Invalid pairings give a warning and exclude that metric from interpretation.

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

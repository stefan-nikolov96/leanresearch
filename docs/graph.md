# Running the research skill with LangGraph

The default workflow gives the agent direct access to [the three tools](architecture.md).
For investigations that need a budget or a restart point, pass the same agent a
[research brief](../skills/leanresearch/SKILL.md) and use `leanresearch.graph.run_research`.
This optional runner requires `pip install -e '.[langgraph]'` in the checkout.
It runs one action at a time. There is no model provider dependency.

For a persistent proposal queue, selective repairs and explicit screens before
experimentation and nomination, use the [reviewed workflow](reviewed.md).
It counts every research callback. The direct runner below meters tool calls.

## Try it offline

From a checkout with the extra installed, run the [gauge example](../examples/gauge_graph.py).

```sh
.venv/bin/python -m examples.gauge_graph --run-id practice --pause
.venv/bin/leanresearch evidence .leanresearch/gauge-graph.db practice
.venv/bin/python -m examples.gauge_graph --run-id practice --resume
```

The example supplies a deterministic policy. It tests the sensitivity of a
one-change forecast with Z3, compares it with persistence, then consults the
archived Lean Finder results **only if** the first forecast improves development
MAE. A relevant triangle inequality motivates checking the two-change rule.
A tie on the first comparison ends the investigation after two tool calls.

On the published traces the example spends five calls and nominates step 5,
the experiment with `p = q = 2`. The pause leaves seven journal entries ending
with the selection. Resume scores only that rule and persistence on 495 matched
holdout observations. The eighth entry contains the exact MAEs, `96841/123750`
and `3656/4125` respectively. A completed run can be reopened with `--resume`.
Use a fresh ID to repeat the example.

## Connect a decision policy

```mermaid
flowchart LR
    choose{Choose next action} -->|Budget available| execute[Call selected tool]
    execute -->|Result or failure| choose
    choose -->|Finish or budget exhausted| freeze[Record selection]
    freeze -->|No nomination or no evaluator| endRun[End]
    freeze -->|One nomination| confirm[Confirm once]
    confirm --> endRun
```

Supply `run_research(database, run_id, question=..., hypotheses=..., budget=...,
decide=..., tools=..., confirm=...)`. The agent can be any trusted synchronous
callback. The runner passes `decide(state)` the question, current list of
hypotheses, remaining call count and a copy of the ordered history. It expects
one of two responses.

| Response | Effect |
| --- | --- |
| `Action(tool, reason, inputs, hypotheses=None)` | Reserve a call and run `tools[tool](**inputs)`. Supply a replacement list to update the hypotheses. |
| `Finish(reason, nomination=None)` | Keep the incumbent or freeze one successful experiment by its one-based step. |

Use the reason to describe the decision a result could change. Start with
competing explanations grounded in the data, domain and mathematical structure.
A missing bound might warrant a search. A claim that would eliminate an entire
family might warrant verification. A comparison can settle competing empirical
predictions. Skip steps that would make no difference.

Register a subset of `discovery`, `verification` and `experiment` with adapters for
the task. Bind datasets, caches, Z3 expressions and forecast functions in trusted
Python code. Give the agent only the intended parameters. For example, register
`lambda query: match(query, cache=library)` for local discovery. Each request uses
JSON keyword arguments. Results use the journal's JSON representation, including
dataclasses as objects and fractions as exact strings. Each history entry includes
`step`, `tool`, `reason`, `inputs`, `hypotheses`, `result` and `error`.

Each tool attempt costs one call, including misses and exceptions. A final policy
decision can nominate a candidate at zero remaining calls. Requesting further work
then ends the run as `exhausted`. The budget counts registered invocations. Meter
candidates inside a batch, model tokens, time and other resources separately.
For a matched study, constrain each experiment adapter to one candidate, and
charge all arms for the same work.

## Confirmation and recovery

Set the acceptance criteria before search. A separate `confirm(step)` callback
receives only the frozen experiment and returns a dictionary with a boolean
`accept` and supporting evidence. It runs outside the search budget. Acceptance
yields `recommended`. Rejection, malformed confirmation or a confirmation
exception retains the incumbent. Inspect `confirmation` for errors. A nomination
without a confirmation callback remains `unconfirmed`. There is no route back
to search. Use another untouched sample for the final workflow comparison.

Use `pause=True` to stop with status `paused` before confirmation. Use `resume=True`
with the same database, ID and setup to continue, including after an interruption.
A pause requested at the start survives an interruption during search. The
runner checks the question, original hypotheses, budget, tool names and presence
of confirmation. Keep code, data fingerprints and acceptance rules fixed yourself.
The public example verifies the holdout digest. Callbacks run locally with the
caller's access, so keep withheld data outside the policy's reach.

Use a trusted local SQLite file and a single writer per run. The [LangGraph
checkpointer](https://docs.langchain.com/oss/python/langgraph/persistence)
stores pending requests and routing state in the same file as the evidence
journal. Keep journal entries intact. Committed results are reused on recovery.
A process stopped during a callback before it records a result may repeat that
callback. Make external effects idempotent and avoid putting credentials into
prompts, inputs, errors or checkpoints.

## Test and compare

Run `.venv/bin/python -m unittest -v tests.test_graph tests.test_gauge_graph`
with the extra installed. The tests include an independent forecast oracle,
failure recovery and the early-stop branch.

Run `.venv/bin/python -m scripts.compare_graph` to compare the same deterministic
policy with and without checkpoints. Both paths write local evidence. The script
checks each tool result, the nomination and confirmation for equality. It warms
both paths once, alternates their order for six pairs on fresh databases, and
reports median wall time including journal writes and graph construction. SQLite
timings depend on the filesystem. These measurements exclude model inference.

To compare C with and without orchestration, keep the agent, skill, tool
adapters, data, budget and acceptance criteria identical. Compare nomination
and final decision separately. Measure elapsed time and failed or repeated
calls alongside the [five benchmark dimensions](../skills/benchmark-leanresearch/SKILL.md).
The published fixture exercises execution and recovery. Claims about discovery
quality require fresh matched tasks.

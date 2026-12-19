# A research loop with selective review

Use [run_reviewed](../src/leanresearch/reviewed.py) when a proposal needs to earn an
experiment and the measured result needs to earn a decision. For an agent choosing
each tool call directly, use [run_research](graph.md). Both use the same local
SQLite checkpoints, journal and confirmation boundary.

```mermaid
flowchart TD
    O[Fix objective and inspect data] -->|Observations| D[Independent discovery]
    O -->|Interpretations| Q[Prioritize queue]
    D --> Q
    Q --> F[Formalize and check]
    F --> H{Hypothesis screen}
    H -->|Pass| P[Design experiment]
    P --> X{Experiment screen}
    X -->|Pass| E[Execute and measure]
    E --> R{Evidence screen}
    R -->|Pass| Q
    H & X & R -->|Concern| A[Explain objection and route repair]
    H & X & R -->|Uncertain| T[One pilot then rescreen or defer]
    Q -->|Finish| S[Retain or freeze one candidate]
    S -->|Nomination| C[Independent confirmation]
```

## Try it offline

From a checkout with the [optional dependencies](graph.md) installed, run the
[gauge example](../examples/gauge_reviewed.py). Choose a fresh run ID each time.

```sh
.venv/bin/python -m examples.gauge_reviewed --run-id practice --pause
.venv/bin/leanresearch evidence .leanresearch/gauge-reviewed.db practice
.venv/bin/python -m examples.gauge_reviewed --run-id practice --resume
```

The example fits the relation between successive changes on 246 development
origins. Extrapolating the last change by the fitted slope of 0.6 looks promising.
Z3 finds a counterexample to its required sensitivity guarantee. With errors
`(1, -1, 1)`, the output changes by 2.2, above the 1.4 limit. That proposal
leaves the queue before any backtest.

A local Lean Finder result motivates combining errors before applying the
triangle inequality. The remaining two forecasts pass verification and run on
identical windows. The rule using both changes wins on development MAE. The
runner freezes it before opening the public practice holdout. Inspect the
journal for seven screens, one argument, two experiments and 26 of 32 calls
spent. This exercises a deterministic policy on known data. It cannot establish
whether agent decisions improve.

## Connect an agent

```python
from leanresearch.reviewed import run_reviewed

result = run_reviewed(
    database, run_id, objective=objective, budget=32,
    policy=policy, screen=screen, tools=tools, confirm=confirm,
    audit=independent_reviewer, audit_rate=0.1, pause=True,
)
```

Supply a JSON objective with nonempty strings for `question`, `baseline`,
`metric`, `success` and `constraints`. Include the direction, minimum effect,
tie policy and eligible population in the rule. Keep the primary outcome
distinct from the training objective. Extra fields can pin dataset and code
identifiers. The scorer implements the rule in code. The graph cannot infer
its meaning from the prose.

Every callback receives a copy of its inputs. Keep responses small and
serializable as [journal evidence](../src/leanresearch/journal.py). Return a
dictionary for each phase. The [research skill](../skills/leanresearch/SKILL.md)
covers the scientific judgment behind these fields.

### Policy

Implement `policy(phase, view)`. The view always includes `objective`, `facts`
and `remaining`.

| Phase | Return |
| --- | --- |
| `reconnaissance` | `facts` maps short IDs to sourced observations, diagnostics, constraints or open questions. Put tentative explanations in a separate `interpretations` list of strings. |
| `discover` | `proposals` is a list of records with unique `id`, `idea`, `observation` (a fact ID), `prediction` and `falsifier`. Include supporting searches in an optional `leads` list. Preserve source, assumptions and use. |
| `prioritize` | Return `next` and `reason`. Select a queued ID, request `discover` for fresh alternatives, or `finish`. On finish omit `nomination` to retain the incumbent or name one eligible completed ID. |
| `formalize` | Give the selected `proposal` a precise `domain` and `claim`. Supply `verification` keyword arguments for a required check or an `empirical` explanation of why the question needs observations. |
| `design` | Specify `protocol`, `control` and the exact `inputs` dictionary for the experiment. Review timing, transforms, controls and implementation before execution. |
| `argue` | Address the specific `concern` at this `stage`. Return `objection`, decision `impact`, cheapest decisive `test` and a `route` from the repair table below. |

The initial discovery view excludes interpretations. For genuine independence,
start a fresh context with only that view. Routes back to discovery can carry
explicit repair feedback. Prioritization sees `interpretations`, `queue`,
`leads`, `completed`, `rejected` and `deferred`. Each reviewed measurement
becomes a new fact named `result_<id>`. Use IDs without dots and avoid the
reserved proposal names `discover` and `finish`. A revised proposal gets a
fresh identity. A repaired design can keep the same proposal.

### Tools

Register trusted functions in `tools`. They run with the caller's access.
Bind private datasets and executable code locally. Keep final outcomes out
of reach of every search callback.

| Function | Contract |
| --- | --- |
| `verification(**kwargs)` | Optional unless requested. Return the check with `status` and relevant supporting evidence. Only `proved` for a guarantee or `feasible` for `mode="exists"` satisfies a required check. A pilot cannot establish a universal guarantee. |
| `experiment(**inputs)` | Run the approved design on development data. Return a nonempty result record, ideally with reproducible predictions or an immutable artifact handle. |
| `measure(view)` | Score `result` against the original objective. Return `baseline`, `metric`, candidate `value`, baseline `reference` and boolean `meets_rule`. Include coverage and material uncertainty. |
| `pilot(view)` | Optional. Use `concern` and `stage` to run a small discriminating check. Return a nonempty record. Bound its cost inside the tool. |

### Screens and audits

Implement `screen(stage, view)`. The view contains the proposal and its
available evidence, including `formalization`, optional `verification`,
`design`, `result` and `measurement` as the work progresses. Start with the
strongest reason the next decision might be wrong.

| Stage | Example of a compact pass |
| --- | --- |
| `hypothesis` | `{"verdict":"PASS","refs":["facts.momentum","verification.status"]}` |
| `experiment` | `{"verdict":"PASS","refs":["formalization.claim","design.inputs"]}` |
| `evidence` | `{"verdict":"PASS","refs":["objective.metric","measurement.value"]}` |

Each reference resolves against the current view. Cite the motivating fact
and use `formalization.claim` instead of solver status for an empirical
hypothesis. A design may cite `design.protocol` and an evidence review may
cite `objective.success`. Reference checks establish traceability. The
reviewer still has to check whether the cited facts support the decision.

- **PASS** advances without a written argument. A valid negative measurement
  belongs in the brief and cannot be nominated.
- **CHALLENGE** includes a short `concern` and triggers argumentation. A
  contradicted required check or changed baseline or metric overrides a
  mistaken pass. Inspect `override` beside the original verdict in the journal.
- **INCONCLUSIVE** names the missing observation in `concern`. One pilot
  per screen can return the question to the same reviewer. A subsequent pass
  must also cite `pilot.<field>`. With no pilot or continued uncertainty the
  proposal is deferred.

To sample passes, provide a separate `audit(stage, view)` using the same
verdict contract and a fresh context. It receives the evidence without the
first verdict. The default sample rate with an auditor is 10%. A deterministic
draw from run ID and call number preserves the sample across restarts. An
audit concern has the same effect as a screening concern.

### Selective repair

| Route | Effect |
| --- | --- |
| `formalize` | Revisit the claim, then repeat applicable checks. |
| `design` | Keep the reviewed claim. Replace the design and discard any downstream results from consideration. |
| `measure` | Rescore the recorded experiment without running it again. |
| `discover` | Reject the current proposal and request alternatives with feedback. Preserve the rest of the queue. |
| `reject` or `defer` | Record the disposition and reprioritize. |

The affected callback receives `feedback`. Earlier stages cannot jump past
their own review. Prior evidence stays in the journal.

## Budget and recovery

Every policy, tool, screen, pilot and audit invocation costs one unit, including
failures. The final choice needs a unit. The runner skips a full experiment
when there is insufficient budget to execute, measure, review and choose.
Further objections can still exhaust the budget. Count nested searches,
tokens, time and compute separately when comparing with the original runner,
which charges only for tool calls.

Tool exceptions defer the active candidate. Invalid records or policy and
reviewer exceptions end the study with `failed`. Exhaustion leaves the incumbent
in place. A nomination without an evaluator is `unconfirmed`. A separate
`confirm(step)` receives only the frozen experiment and returns a record with
boolean `accept`. Rejection, malformed output or an evaluator exception retains
the incumbent. Confirmation never feeds back into the queue.

Use one writer and a trusted SQLite file. Use `resume=True` with the same setup
after a pause or interruption. Committed responses are reused. An interrupted
callback can repeat before its evidence commits. Pin code and data yourself,
and make costly jobs restartable. Input projection cannot isolate external
memory shared by callbacks.

Run the [blind screening exercise](../benchmarks/screening/README.md) to
evaluate a reviewer independently of the research policy. For integration tests
with LangGraph installed, run `.venv/bin/python -m unittest -v tests.test_graph tests.test_gauge_graph`.

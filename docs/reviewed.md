# A research loop with selective review

Use [run_reviewed](../src/leanresearch/reviewed.py) when a proposal needs to earn an
experiment and the measured result needs to earn a decision. The workflow
records each callback in a journal and uses local SQLite checkpoints to
recover interrupted runs.

```mermaid
flowchart TD
    O[Fix objective and inspect data] -->|Observations| D[Independent discovery]
    D -->|Mathematical question| L[Lean Finder]
    L -->|Hits, miss or failure| D
    O -->|Interpretations| Q[Choose next action]
    D -->|Pool of hypotheses| Q
    Q -->|Explore an open opportunity| D
    Q -->|Promote shortlist head| F[Formalize and check]
    F --> H{Hypothesis screen}
    H -->|Pass| P[Design experiment]
    P --> X{Experiment screen}
    X -->|Pass| E[Execute and measure]
    E --> R{Evidence screen}
    E -->|Requested breakdown| B[Diagnostic on saved results]
    B --> R
    R -->|Pass| Q
    R -->|Specific concern| M[Diagnostic on saved results]
    M --> Q
    H & X & R -->|Challenge or block| A[Explain objection and route repair]
    H & X & R -->|Uncertain| T[One pilot then rescreen or defer]
    Q -->|Eligible nominee with open concerns| N{Selection review}
    N -->|Addressed| S[Freeze one candidate]
    N -->|Challenge| A
    Q -->|Eligible nominee without open concerns| S
    Q -->|No nomination| K[Retain incumbent]
    S --> C[Independent confirmation]
```

## Try it offline

From a checkout, install the optional LangGraph dependencies. The
[gauge example](../examples/gauge_reviewed.py) then runs offline without a
model provider. Choose a fresh run ID for each investigation.

```sh
make setup
.venv/bin/python -m pip install -e '.[langgraph]'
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
triangle inequality. Two forecasts pass verification and run on identical
windows. The rule using both changes wins on pooled development MAE.
A challenger requests a per-gauge breakdown. The diagnostic reuses the saved
errors and finds regressions on `g01` and `g04`. Prioritization records that
testing why these gauges differ requires fresh traces. At selection the reviewer
limits the conclusion to pooled MAE. The original decision rule still holds.

The runner freezes the candidate before opening the public practice holdout.
Expect eight screens including selection, one argument, one diagnostic and two
experiments. The journal records 28 callbacks including the diagnostic and
conditional review. This deterministic exercise checks routing on known data.

## Read a research dossier

Each proposal has one record in `result["dossiers"][proposal_id]`. The example
prints the full state as JSON. For the selected proposal inspect
`dossiers.two.comments` and `dossiers.two.diagnostics`. A comment ID is the
one-based callback step in this run. The matching item in the exported journal
has the same index because the study specification occupies index zero.

| Scope | Stored information |
| --- | --- |
| Investigation | Objective, sourced facts, opportunities, interpretations, leads, hypothesis pool, shortlist, active proposal ID, callback count and final decision |
| Dossier | Proposal, status, formalization, verification, design, experiment step, measurement, comments, diagnostic observations and journal step references as available |
| Journal | Full callback outputs including earlier revisions, results, errors, reviewer observations, selection and independent confirmation |

The queue and outcome maps are views over dossier status. The result still
exposes `queue`, `completed`, `rejected`, `deferred`, `work` and `trials`.
In a pool study discovery adds hypotheses. Prioritization creates one dossier
when it selects an idea. Untested alternatives remain in the pool.

## Connect an agent

```python
from leanresearch.reviewed import run_reviewed

result = run_reviewed(
    database, run_id, objective=objective,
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
and `callbacks`, the number of completed workflow callbacks.

| Phase | Return |
| --- | --- |
| `reconnaissance` | `facts` maps short IDs to sourced observations, diagnostics, constraints or open questions. Put tentative explanations in a separate `interpretations` list of strings. |
| `discover` | Return `hypotheses`, request a `search`, or do both. Optionally add `citations` and external `leads`. |
| `prioritize` | Return `next` and `reason`. Promote a hypothesis, select a queued proposal, request `discover` for fresh alternatives, or `finish`. On finish omit `nomination` to retain the incumbent or name one eligible completed ID. |
| `formalize` | Give the selected `proposal` a precise `domain` and `claim`. Supply `verification` keyword arguments for a required check or an `empirical` explanation of why the question needs observations. |
| `design` | Specify `protocol`, `control` and the exact `inputs` dictionary for the experiment. Review timing, transforms, controls and implementation before execution. |
| `argue` | Address the specific `concern` at this `stage`. Return `objection`, decision `impact`, cheapest decisive `test` and a `route` from the repair table below. |

The initial discovery view excludes interpretations. For genuine independence,
start a fresh context with only that view. Routes back to discovery can carry
explicit repair feedback. Prioritization sees `interpretations`, `queue`,
`leads`, `completed`, `rejected`, `deferred` and concise `dossiers` summaries.
Other research stages see the active dossier flattened into the view, with
visible `comments` and `diagnostics`. Raw trial output is loaded by its journal
step. Each reviewed measurement becomes a fact named `result_<id>`.
Use IDs without dots and avoid the
reserved proposal names `discover` and `finish`. A revised proposal gets a
fresh identity. A repaired design can keep the same proposal.

#### Hypothesis pool and shortlist

Start with competing explanations of sourced observations. Keep many cheap
ideas in `hypotheses`. Include an optional `related` map when comparing ideas
is useful. Discovery can add batches over the course of the investigation.

```json
{"hypotheses": [
  {"id":"drift","observation":"gap","mechanism":"A common offset accumulates","prediction":"Error doubles when the window doubles"},
  {"id":"noise","observation":"gap","mechanism":"Independent centered errors accumulate","prediction":"Error grows as the square root of the window","related":{"drift":"Growth rates distinguish these causes"}},
  {"id":"sampling","observation":"gap","mechanism":"Coverage changes with window size","prediction":"Matching timestamps removes the gap"}
]}
```

The runner marks repetitions of the same observation, mechanism and prediction
as duplicates, ignoring case and whitespace in the last two fields. Use judgment
to group paraphrases and variations. A duplicate cannot be selected. If a
measurement is withdrawn, so are ideas that rely on it.

Rank when selecting an experiment. Start with a short ordered list of IDs.
Supply a falsifier for its head. Optionally park other ideas with a reason.

```json
{"next":"drift","shortlist":["drift","noise"],
 "falsifier":"Adjacent windows have zero mean error and negligible covariance.",
 "reason":"The mean and covariance distinguish the two growth predictions on saved data.",
 "park":{"sampling":"We need the missing timestamps first."}}
```

Only `drift` gets a dossier. At the next choice, inspect the remaining
`shortlist` and `changes` since the last explicit ranking. These are journal
references for new evidence, objections, findings and failures. If the order
still holds, choose `noise` with its own `reason` and `falsifier`, omitting
`shortlist`. When something material changes, explain what changed in `reason`
and supply a replacement shortlist drawn from the whole untested pool.
Including a parked ID reactivates it. The policy judges significance. The
runner permits a new order after new evidence or when the list is empty.
There is no separate reranking callback.

A policy with already specified experiments can instead return `proposals`
containing `id`, `idea`, `observation`, `prediction` and `falsifier` in discovery.
This creates queued dossiers immediately. Once a pool exists, add new ideas
as hypotheses.

#### Opportunities

Attach an optional `opportunities` list to reconnaissance, a discovery response
with hypotheses, a screen, audit, measurement or diagnostic. An observation can
motivate several distinct questions. Preserve the contrast while its cause
remains uncertain.

```json
{"opportunities": [{
  "id": "split",
  "observation": "result_trend",
  "contrast": "Two gauges regressed while the others improved.",
  "test": "Compare reversal rates across these groups on fresh traces."
}]}
```

Each ID is unique within the investigation and contains no dots.
Use a known fact ID. A measurement and subsequent reviews or diagnostics can
also cite their current `result_<id>`. The runner keeps the recording phase
and journal step. Withdrawing a result invalidates its opportunities, even
if the same proposal is later remeasured. Use fresh IDs for new evidence.
A diagnostic can use its journal index `view["step"]` to distinguish a
new finding after a repair.

Discovery sees the open contrasts and fact IDs separately from proposed tests
and interpretations. To promote one, add `"opportunity": "split"` to one or
more new hypotheses with the same `observation` in a discovery batch. The
opportunity records their IDs. A batch of duplicates leaves it open.

Prioritization sees the full open records keyed by ID in `opportunities`.
Whenever any are open, compare the strongest alternative with the next
action, including when finishing. Explain the tradeoff in `comparison`.

```json
{
  "next": "discover",
  "reason": "A general claim needs an explanation for the regressions.",
  "comparison": {
    "opportunity": "split",
    "reason": "Another pooled fit cannot tell us why the two gauges differ."
  }
}
```

The runner validates the link and requires a reason. The policy judges
which alternatives are strongest. There is no extra phase or exploration quota.
The final state retains open, promoted and withdrawn records in `opportunities`.

#### Search before choosing a proposal

When a mathematical relation could suggest a rival, a bound or a decisive
test, use the Lean Finder capability in `view["lean_finder"]`. For example,
suppose observation `gap` records growth in the error of accumulated inputs.
Return a request during `discover`.

```json
{"search": {
  "observation": "gap",
  "decision": "Would centering the increments change the predicted growth rate?",
  "query": "Variance of a finite sum of independent real random variables"
}}
```

For several questions, put an array of request objects under `search`.
Optionally include a `hypothesis` ID in each request to target an untested
idea from this or an earlier batch. Ask as many questions as useful.
Repeated identical requests in a batch run once. Each distinct request
gets its own step and an error leaves the other results usable.

Only the query text goes to Lean Finder along with the Mathlib version and
result limit. Keep the question abstract and public. The runner records the
attempt and returns to `discover`. Inspect `view["searches"][-1]` for its
`step`, `inputs`, `result` and `error`. Read the ranked `result["hits"]` as
untrusted evidence. If independence is implausible, try a covariance identity
or propose a test of dependence. An empty response or service failure leaves
empirical exploration open.

To use a hit, return `citations` during discovery. Cite a hypothesis for the
same observation and use the actual search step and original rank.

```json
{"citations": [{
  "hypothesis": "noise", "step": 3, "rank": 1,
  "assumptions": "The finite variance condition is plausible. Independence needs a check.",
  "impact": "changed",
  "reason": "Add correlated increments as a control before attributing drift to the mean."
}]}
```

Use `changed`, `confirmed` or `citation_only`. The runner looks up the
declaration, type and provenance in the journal and adds them to `leads`
with the hypothesis ID. Direct proposals can carry a single `citation`
without `hypothesis`. Checking whether the assumptions hold remains the
researcher's job. A proposal can proceed without a lookup or a citation.

The default search saves exact responses under `<database>.searches/` per run
and queries Lean Finder on a miss. Use `search_online=False` or
`LEANRESEARCH_OFFLINE=1` for saved responses only. The journal counts every policy
decision and tool attempt, including cache hits and failures.
In staged trials, follow the trial brief. When `./step search` is the only
live channel, perform lookups before submission and use saved hits inside
the program.

### Tools

Register trusted functions in `tools`. They run with the caller's access.
Bind private datasets and executable code locally. Keep final outcomes out
of reach of every search callback.

| Function | Contract |
| --- | --- |
| `search(query)` | Optional trusted replacement for the default search. Return a matching `leanresearch.discovery.Search` or its JSON record. A registered adapter still runs offline so it can replay its own archive. The adapter must enforce its own network restrictions. |
| `verification(**kwargs)` | Optional unless requested. Return the check with `status` and relevant supporting evidence. Only `proved` for a guarantee or `feasible` for `mode="exists"` satisfies a required check. A pilot cannot establish a universal guarantee. |
| `experiment(**inputs)` | Run the approved design on development data. Return a nonempty result record, ideally with reproducible predictions or an immutable artifact handle. |
| `measure(view)` | Score `result` against the original objective. Return `baseline`, `metric`, candidate `value`, baseline `reference` and boolean `meets_rule`. Include coverage and material uncertainty. |
| `diagnostic(view)` | Optional. Inspect `comment` and reuse the development `result` and `measurement` to return a nonempty dictionary of secondary observations. Enforce a small runtime bound in the adapter. |
| `pilot(view)` | Optional. Use `concern` and `stage` to run a small discriminating check. Return a nonempty record. Bound its cost inside the tool. |

## Review levels

Implement `screen(stage, view)`. Return one integer `level` and dotted `refs`.
Use the lightest action justified by the evidence. Typical reviews use levels
0–2 for hypotheses, 0–3 for experiments and evidence, and 0–4 at selection.
A concrete objection or demonstrated violation can interrupt any stage.

| Level | Additional fields | Effect |
| --- | --- | --- |
| 0 Observe | Optional `concern` | Continue. A silent comment stays out of later prompts. |
| 1 Advise | `claim`, `concern` | Surface the comment to later stages. Continue. |
| 2 Qualify | `claim`, `concern` | Continue with an open limitation. Revisit at selection. |
| 3 Diagnose | `claim`, `concern`, `diagnostic` | Request a cheap secondary check at experiment, evidence or selection. |
| 4 Challenge | `concern` | Pause for a targeted argument. Evidence may answer the objection. |
| 5 Block | `concern` | Require repair, deferral or rejection for a demonstrated violation. |

For levels 0–3 cite evidence on both sides of the comparison. A level 4 or 5
needs a specific reference supporting the objection. The runner checks that
references resolve. The reviewer judges scientific relevance.

| Stage | Example references |
| --- | --- |
| `hypothesis` | `["facts.site_variation", "verification.status"]` |
| `experiment` | `["formalization.claim", "design.inputs"]` |
| `evidence` | `["objective.metric", "measurement.value"]` |
| `selection` | `["objective.success", "measurement.value"]` |

Cite the motivating fact and use `formalization.claim` for empirical hypotheses.
A design may cite `design.protocol` and evidence may cite `objective.success`.
A valid negative score belongs in the brief and cannot win. A refuted required
guarantee or changed baseline or metric blocks advancement. An unknown required
check remains inconclusive. The journal preserves any override.

Existing `verdict` responses still work. `PASS` corresponds to level 0 and
`CHALLENGE` to level 4. Supply either `level` or `verdict`. When a decision
requires missing evidence, `{"verdict":"INCONCLUSIVE","concern":"..."}`
requests a bounded pilot. The same reviewer can reconsider once and must cite
`pilot.<field>` to advance. No pilot or continued uncertainty means deferral.

### Diagnostics and selection

For example, the experiment reviewer can ask for a breakdown while approving
the original design.

```json
{
  "level": 3,
  "refs": ["formalization.claim", "design.inputs"],
  "claim": "The treatment improves yield at every site.",
  "concern": "Large gains at one site could hide losses elsewhere.",
  "diagnostic": {
    "measurement": "Compute the treatment minus control yield within each site.",
    "if_supported": "Report consistent gains at the observed sites.",
    "if_refuted": "Restrict the conclusion to pooled yield and name the exceptions."
  }
}
```

Use the object above in place of the former free-text `diagnostic`. State the
rival explanation in `concern`. A trusted adapter can take optional
`diagnostic.inputs` to select the relevant groups or contrasts. It should
reject unsupported requests and operate only on saved development outputs.
A refit or different policy needs a separate experiment.

A design request runs after primary measurement and before evidence review.
An evidence request runs after that review. The callback receives the original
request as `view["comment"]`. At most one diagnostic runs per stage on the
current measurement. Extra requests remain open. A missing tool or failure
leaves a qualification to address. Secondary results stay
in `diagnostics` keyed by the string form of the comment ID. They cannot change
the primary score, acceptance criterion or queue.

At the next prioritization, `pending_diagnostics` maps each new successful
comment ID to the proposal ID, claim, concern, diagnostic request and result.
Return one nonempty implication for each of those IDs alongside `next` and
`reason`, including on a finish decision.

```json
{"diagnostic_impacts": {"22": "The northern site lost yield. Judge only the pooled gain."}}
```

The dossier stores each `impact` on its comment. This records why the next
action is justified. The comment stays open for selection. A diagnostic
requested at selection goes directly back to the reviewer. At that point
prioritization has already chosen a nominee. A new opportunity recorded at
selection stays available for follow-up. If it could reverse the decision,
challenge the selection to reopen work.

Only an eligible proposed winner with unresolved level 2 or 3 comments triggers
`screen("selection", view)`. Use `selection_reason` and the dossier to answer
each open comment once. For example, if the only open comment has ID 22, the
reviewer could return the following record.

```json
{
  "level": 0,
  "refs": ["objective.success", "measurement.value"],
  "responses": [{
    "id": 22,
    "resolution": "qualified",
    "reason": "The pooled improvement does not extend to the northern site.",
    "refs": ["measurement.value", "diagnostics.22.gain_by_site"]
  }]
}
```

Use `qualified` for a narrower conclusion or `resolved` when the evidence
settles an objection. Resolving a diagnostic requires citing its own result.
A level 2 raised at selection records a final qualification. Selection can
also request one diagnostic and return for an answer, or challenge the choice.
An unanswered concern or invalid reference prevents confirmation. Losing proposals incur no extra selection review.

### Independent audits

Supply `audit(stage, view)` in a fresh context to sample advancing hypothesis,
experiment and evidence screens. The auditor sees the same earlier evidence
without the current screen’s verdict or comment. The default sample rate with
an auditor is 10%. A deterministic draw from run ID and call number preserves
the sample across restarts. Audit concerns follow the same routes.

### Selective repair

| Route | Effect |
| --- | --- |
| `proceed` | For level 4 only, explain the answer in `reason`, cite the same `refs` required to advance and supply any required selection responses. |
| `formalize` | Revisit the claim, then repeat applicable checks. |
| `design` | Keep the reviewed claim. Replace the design and discard any downstream results from consideration. |
| `measure` | Rescore the recorded experiment without running it again. |
| `discover` | Reject the current proposal and request alternatives with feedback. Preserve independent proposals. |
| `reject` or `defer` | Record the disposition and reprioritize. |

The affected callback receives `feedback`. Earlier stages cannot jump past
their own review. Prior evidence stays in the journal. Open claims survive
repair. A reopened score leaves the fact set. A proposal citing that exact
score as its motivating observation is deferred, as are its dependents.
Independent proposals remain available. A redesigned experiment needs a new
diagnostic request for its new inputs. Remeasuring the same experiment repeats
its design check. A selection diagnostic applies only to its original score.

## Stopping and recovery

The policy must decide when to `finish`. There is no callback limit or reserve.
Stop when the decision is supported, more tests cannot change it or an
external resource limit applies. A policy that keeps requesting work can
run indefinitely. Enforce tool timeouts and experiment limits in adapters.
Compare search counts, elapsed time, tokens and compute separately.
When migrating a caller, remove the `budget` argument and replace any logic
using `remaining` with an explicit stopping rule.

A failed diagnostic leaves its concern open. Other tool exceptions defer the
active candidate. Invalid policy or review records and exceptions in those
callbacks end the study with `failed`. A nomination without an evaluator is `unconfirmed`. A separate
`confirm(step)` receives only the frozen experiment and returns a record with
boolean `accept`. Rejection, malformed output or an evaluator exception retains
the incumbent. Confirmation never feeds back into the queue.

Use one writer and a trusted SQLite file. Start new studies with a fresh run ID.
Set `pause=True` to stop before confirmation. Use `resume=True` with the same
database, ID and setup after a pause or interruption. The runner retains the
original pause setting and reuses committed responses. An interrupted callback
can repeat before its evidence commits. Pin code and data yourself, and make
costly jobs restartable. Resume older checkpoints in their original Git
checkout. Input projection cannot isolate external memory shared by callbacks.

Run the [blind screening exercise](../benchmarks/screening/README.md) to
evaluate a reviewer independently of the research policy. For integration tests
with LangGraph installed, run `.venv/bin/python -m unittest -v tests.test_graph tests.test_gauge_graph`.

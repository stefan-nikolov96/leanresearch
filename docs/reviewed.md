# A research loop with selective review

This guide describes the historical reviewed workflow. Earlier benchmark results and its stored run records call it B. For current autonomous research use the [default skill](../skills/leanresearch/SKILL.md).

In [managed empirical research](projects.md#run-the-reviewed-workflow), the agent proposes
explanations, checks assumptions and runs small experiments to decide
what merits development. An independent auditor reviews the
[research handoff](#hand-research-to-a-developer). A separate developer
owns refinement and final selection.

The workflow records each callback in a journal and uses local SQLite
checkpoints to recover interrupted runs. Standalone hosts can also use
[run_reviewed](../src/leanresearch/reviewed.py) to nominate a candidate for
independent confirmation by experiment, proof or computation.

This diagram starts with a structured problem. [Starting with a prompt](#start-from-a-prompt)
changes the steps before the first priority decision.

```mermaid
flowchart TD
    O[Read problem and inspect data] -->|Observations| D[Independent discovery]
    D -->|Mathematical question| L[Lean Finder]
    L -->|Hits, miss or failure| D
    O -->|Interpretations| Q[Choose next action]
    D -->|Pool of hypotheses| Q
    Q -->|Explore an open opportunity| D
    Q -->|Promote shortlist head| F[Formalize and check]
    Q -->|Ready empirical plan| Y{Review claim and design together}
    Y -->|Pass| E
    Y -->|Challenge or block| A
    F --> H{Hypothesis review}
    H -->|Empirical claim| P[Design experiment]
    H -->|Verified proof or computation| R
    P --> X{Experiment review}
    X -->|Pass| E[Execute and measure]
    E --> R{Evidence review}
    E -->|Requested breakdown| B[Diagnostic on saved results]
    B --> R
    R -->|Pass| Q
    R -->|Specific concern| M[Diagnostic on saved results]
    M --> Q
    H & X & R -->|Challenge or block| A[Explain objection and route repair]
    H & X & R -->|Uncertain| T[One pilot then review again or defer]
    Q -->|Rank tested directions| J{Independent handoff audit}
    J -->|Revise| Q
    J -->|Approved| V[Return research handoff]
    Q -->|Standalone nomination| N{Independent selection audit}
    N -->|Approved| S[Freeze one candidate]
    N -->|Challenge or block| A
    A -->|Reconsider a valid nomination| Q
    Q -->|Abstain| K[Retain incumbent]
    S --> C[Independent confirmation]
    C -->|Accepted| Z[Return solution proposal]
    C -->|Declined| K
```

## Try it offline

From a checkout, install the optional LangGraph dependencies. The
[gauge example](../examples/gauge_reviewed.py) demonstrates standalone
confirmation offline without a model provider. Choose a fresh run ID
for each investigation.

```sh
make setup
.venv/bin/python -m pip install -e '.[langgraph]'
.venv/bin/python -m examples.gauge_reviewed --run-id practice --pause
.venv/bin/leanresearch evidence .leanresearch/gauge-reviewed.db practice
.venv/bin/python -m examples.gauge_reviewed --run-id practice --resume
.venv/bin/leanresearch solution .leanresearch/gauge-reviewed.db practice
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
testing why these gauges differ requires fresh traces. At selection the auditor
checks full coverage, recomputes pooled MAE from per-gauge errors and compares
the winner with the one-change rule. The conclusion covers pooled MAE only.

The runner freezes the candidate before opening the public practice holdout.
Expect six screens, two family audits, one selection audit, one argument,
one diagnostic and two experiments. The journal records 29 callbacks.
This deterministic exercise checks routing on known data.

For a proof and a computation, run `python -m examples.direct_evidence`.
The [rectangle example](../examples/direct_evidence.py) uses Z3 to bound
the area and separately computes the maximum by balancing the sides.
The auditor checks the squared-difference identity. The independent
evaluator enumerates all nine admissible widths. Both runs use temporary
databases and need no empirical trials.

## Read a research dossier

Each proposal has one record in `result["dossiers"][proposal_id]`. The example
prints the full state as JSON. For the selected proposal inspect
`dossiers.two.assessment`, `dossiers.two.comments`, `dossiers.two.diagnostics`
and `dossiers.two.selection_review`. A comment ID is the
one-based callback step in this run. The matching item in the exported journal
has the same index because the study specification occupies index zero.

| Scope | Stored information |
| --- | --- |
| Investigation | Objective, sourced facts, opportunities, interpretations, leads, hypothesis pool, shortlist, active proposal ID, callback count and final decision |
| Dossier | Proposal, status, formalization, verification, design, experiment step, measurement, assessment, comments, diagnostic observations and journal step references as available |
| Journal | Full callback outputs including earlier revisions, results, errors, reviewer observations, final decision and any independent confirmation |

The queue and outcome maps are views over dossier status. The result still
exposes `queue`, `completed`, `rejected`, `deferred`, `work` and `trials`.
In a pool study discovery adds hypotheses. Prioritization creates one dossier
when it selects an idea. Untested alternatives remain in the pool.

## Hand research to a developer

[Workspace](projects.md#run-the-reviewed-workflow) uses this route for new empirical
studies with an experiment tool and no confirmation callback. Existing runs
keep their saved settings. To use the same route with a low-level `Study`,
set `research_only=True` and omit `confirm`.

Stop once the evidence identifies a useful next test for a developer.
At `prioritize`, replace a standalone nomination with a ranked list.

```json
{
  "next": "finish",
  "reason": "The two-change rule leads overall. Try the simpler rule on gauges where the leader regresses.",
  "directions": [
    {"id": "two", "next_test": "Vary the weight while keeping the sensitivity bound fixed."},
    {"id": "one", "next_test": "Compare the rules on fresh traces from the two weaker gauges."}
  ]
}
```

Use distinct IDs of completed, valid, reviewed experiments. A direction
can include a refuted prediction or a score below the baseline. Explain
what the next test can still resolve. Keep the original assessment intact.
Omit `nomination`. If no direction merits development, omit `directions`
as well to retain the incumbent. In either case address open opportunities
and pending diagnostics as usual. Discovery without an evaluation still
ends with a [shortlist of hypotheses](#start-from-a-prompt).

The host gives `audit("handoff", view)` a fresh context. Compare the strongest
omitted alternative and check whether each proposed test could change the
decision. At [levels 0–2](#review-levels), cite `objective.success`,
`measurement.value` for the first direction and
`alternatives.<id>.measurement.value` for each additional direction.
Levels 4–5 return the objection in `handoff_feedback` at prioritization and
the next handoff review. Level 4 challenges a proposed test. Use level 5
with `blocked` set to the invalid experiment ID to withdraw its evidence.
This audit accepts no level 3 diagnostic.

On approval, `status` is `handoff`. The host receives `result["handoff"]`
with the problem, reason and ordered directions. Each direction includes
its proposed test, approach, representation, measurement, assessment and
implementation references. `nomination`, `solution` and `confirmation` are
all `None`. Read the packet again without executing callbacks or programs
using `leanresearch handoff DATABASE RUN` or the Python equivalent for the
[managed example](projects.md#run-the-reviewed-workflow).

```python
from leanresearch.checkpoints import handoff

packet = handoff(run.path / "study.sqlite", "main")
if packet:
    for direction in packet["directions"]:
        print(direction["id"], direction["next_test"])
```

In **B → A**, the host gives a fresh skill-only agent the packet, approved
development inputs and referenced prototypes. A checks the source and
digests, reproduces the relevant measurements and can refine, combine
or discard the ideas. Deduct B’s work from the shared budget before
starting A. Only the host opens the independent evaluation, after A
freezes its choice.

## Read the solution proposal

A standalone study with independent confirmation builds `result["solution"]`
from the confirmed dossier and its journal. The gauge example recommends adding
one fifth of the two-step change to the latest reading. Its proof covers sensitivity
to input errors. The evidence for accuracy is empirical and two gauges regressed.

The solution proposal preserves the problem, approach, claim, domain, assumptions,
prediction, falsifier, implementation inputs, result, tests, rival comparison
and qualifications where available. A formal check carries its own
`checked` claim and domain. A Lean Finder citation retains the search
step, rank and assumptions. `checks` gives the auditor's reasons and
references for each mandatory condition. `source` identifies the original
run and journal steps, including the latest evidence after repair.

Keep replay instructions and input references safe to share. A trusted
experiment or verifier can return an optional `artifact` with a relative
`path` and lowercase hex `sha256` for the tested proof of concept. Export
copies only these two fields. A separate proof supporting an empirical
trial can also supply `implementation.verification_artifact`. Verify the digest before using a local file.
The runner never opens the referenced program.

Paused, unconfirmed, retained, failed and research handoff runs return `None` for `solution`.
Exploratory branches cannot confirm proposals. Historical checkpoint inspection
omits the solution. To retrieve a confirmed proposal later, run
`leanresearch solution DATABASE RUN` on a trusted local study with LangGraph installed.
The command reads the latest checkpoint and matching journal without running callbacks.
It exits with an error if no confirmed proposal is available. The private confirmation
payload stays out of the solution. Review inputs before sharing it.
Earlier runs without the mandatory checks remain available as journal
evidence. To reproduce an older solution, use its original Git checkout.

## Connect an agent

The [managed example](projects.md#run-the-reviewed-workflow) uses a research handoff.
For a standalone study with a confirmation callback use the lower-level runner.

```python
from leanresearch.reviewed import run_reviewed

problem = dict(
    objective="Can extrapolation improve one-step forecasts?",
    constraints="Unit input errors may change a forecast by at most 1.4.",
    acceptance="Strictly lower pooled MAE on matched origins.",
    metric="mae",
    baseline="persistence",
)
result = run_reviewed(
    database, run_id, problem=problem,
    policy=policy, screen=screen, tools=tools, confirm=confirm,
    audit=independent_reviewer, audit_rate=0.1, pause=True,
)
```

Supply the problem directly or [reuse a saved problem](projects.md#use-a-saved-problem-in-the-reviewed-workflow).
For empirical work use nonempty strings for the five fields above. Include direction, minimum
effect, tie policy and eligible population in the rule. Optional `criteria`
and `metric_bound` keep their usual meaning. The scorer implements the rule in code.

For a mathematical problem use `evidence="proof"` or `evidence="computation"`
with `objective`, `constraints` and `acceptance`. Omit the metric, baseline
and metric bound. A computation can have numeric criteria on `value`.
Register a trusted `verification` tool. On formalization provide text for
`model`, `assumptions` and `replay` alongside the claim, domain and
verification arguments. Direct results go from hypothesis to evidence review.
Both evidence and selection cite `objective.success` and `verification.status`,
plus `verification.value` for a computation. Only supported predictions
with all checks passing are eligible. Use `formalize` to repair a direct
result and verify it again. The empirical design and measurement stages
are skipped.

Both entry points translate `objective` to the actors' `question` and `acceptance`
to `success` once. The existing `objective=` input still works, including extra
dataset and code identifiers. Supply exactly one input. Equivalent settings
can resume the same run. Changing the rule requires a fresh run.

Every callback receives a copy of its inputs. Keep responses small and
serializable as [journal evidence](../src/leanresearch/journal.py). Return a
dictionary for each phase. The [reviewed guide](../skills/leanresearch/reviewed.md)
covers the scientific judgment behind these fields.

### Start from a prompt

Pass `prompt=` to `Study` or `run_reviewed` to investigate an open question.
Existing `problem=` and `objective=` studies keep their usual
[policy](#policy).

```mermaid
flowchart TD
    I[Inspect inputs and interpret the request] <-->|Optional early search| L[Lean Finder]
    I -->|Consequential ambiguity| U[Ask the user]
    U -->|Answer| I
    I -->|Sourced brief| S[Choose a mathematical question]
    S -->|Purpose would change the work| U
    S -->|Search or explain a skip| A[Independent ideas from original observations]
    A -->|Keep ideas hidden| D[Generate alternatives using search evidence]
    D <-->|Refine| L
    D --> Q[Compare both sets against the brief]
    Q -->|New user decision| U
    I -->|Only preferences changed| Q
    Q -->|Discovery alone| F[Return shortlist and reasons]
    Q -->|Evaluation defined| T[Continue with formalization and review]
```

This offline example hands decisions to external actors.

```python
from leanresearch.reviewed import Study

study = Study(database, run_id, tools={}, search_online=False,
              prompt="Why do errors rise with load? Could rounding explain it?")
packet = study.start()["pending"]
```

In `reconnaissance`, inspect inexpensive evidence. Supply at least one sourced
observation in `facts` on the first turn. Add observations under fresh IDs
without dots or the reserved `result_` prefix. Choose exactly one action.

- Use a [search request](#search-before-choosing-a-proposal) if mathematics
  could clarify the question. Inspect the results back in reconnaissance.
- Use `clarify` only when the evidence leaves a consequential choice to the
  user. Show how the interpretations change the investigation.
- Return a `brief` as soon as the objective and constraints are clear.
  Record minor assumptions and continue.

```json
{"facts":{"pairs":"The log contains two readings and a reference at each load."},
 "clarify":{"subject":"error","observation":"pairs","impact":"high",
   "resolution_source":"user","question":"Which error should we explain?",
   "alternatives":[
     {"interpretation":"Accuracy","consequence":"Compare each reading with the reference."},
     {"interpretation":"Repeatability","consequence":"Compare the two readings at each load."}]}}
```

Submit the response with [`study.submit(packet["id"], reply)`](#hand-off-a-decision).
For the resulting `user` request, submit `{"answer":"Explain the gap between paired readings."}`.
Even with `run_reviewed`, the user answers externally. Reopen `Study` with
the same settings to recover the request. Reconnaissance sees the answer
in `view["answers"]`. Cite its journal step, here 2, in the next response.

```json
{"brief":{"objective":"Explain why paired readings diverge as load increases.",
          "constraints":"Each load has only two readings.",
          "suggestions":["Check rounding."],
          "sources":{"objective":"answer.2","constraints":"facts.pairs","suggestions":"prompt"}}}
```

Write `brief.objective` as a standalone question with the user's deciding
tradeoff. Both discovery paths receive this question and the constraints.
Neither receives the purpose, raw answers or suggested methods. If reversing
the answer would favor a different result, check that the question changes.
For example, “Reduce missed faults even if inspections increase” distinguishes
two alarm policies without selecting a threshold or disclosing personal details.
Once work is committed, changing the objective requires a new study.

Give each populated brief field a source. Optional `purpose` is text.
`preferences`, `suggestions`, `deliverables` and `assumptions` are lists of
strings. Use `assumption` for an explicit assumption. Only the prompt or a
user answer can supply a purpose. To evaluate proposals, include
`evaluation` alongside `brief` with `acceptance` and the usual
[empirical or direct evidence fields](#connect-an-agent). Register the
corresponding tools at startup.

1. In `structure`, handle `view["outcome_check"]` when present. Give this
   decision to a fresh context. It sees the original request before the
   policy's interpretation can narrow the options. Imagine only one result
   could be delivered. A shared first calculation may serve different goals.

   - If the user settled the priority, include `outcome` alongside `search`
     or `skip_search`. For example, `{"outcome":{"criterion":"List every
     shortest path","rules_out":"Reporting a distance alone"},"skip_search":
     "All paths can be enumerated directly."}` The criterion must appear
     verbatim in the request or an answer. The host checks whether those
     words genuinely exclude the competing result.
   - If plausible goals favor different winners, return only
     `{"outcome":{"observation":"pairs","alternatives":[…]}}` with the
     interpretation and consequence pairs above. The workflow asks about
     purpose before running another search. Keep scientific choices with
     the researchers.

   After a reply, cite what settles the priority. A file format preference
   alone leaves it open. A policy can still request `clarify` directly. This
   replaces `proceed_because` for prompt callers. Structured callers keep
   their existing responses.
2. Use a separate `independent(phase, view)` callback or hand the request
   to an external agent. Start in a fresh context. The agent returns
   [hypotheses](#hypothesis-pool-and-shortlist) from the objective, constraints
   and observations from the first intake response. If none are defensible,
   stop with `{"abstain":"reason"}`. The host must check the wording for hidden
   priors and isolate the two researchers.
   Give them distinct ID prefixes to avoid collisions.
3. Initial `discover` sees searches and, after a lookup, its own submitted
   hypotheses. The view omits independent ideas and duplicate metadata.
   Findings imported from a fork during this step become visible and
   citable at prioritization. Link related ideas only within the current
   batch or to visible hypotheses.
   Return hypotheses and [cite](#search-before-choosing-a-proposal)
   hits that influence each one. The reasons in validated citations count as
   explanations. Use `search_impact` for any remaining new lookups, including
   misses or failures. This general note reaches ranking only.
4. In `prioritize`, compare both sets of ideas with the full brief. Without
   `evaluation`, return `{"next":"finish","shortlist":["id"],"reason":"…"}`
   using at least one actual hypothesis ID. Discovery alone yields no solution proposal.
   With an evaluation, continue through the usual reviews.

Repair a failed check locally or rerank the existing pool when priorities
change. If new evidence requires another human decision, return
`next="clarify"`, a `reason` and a `clarify` request at prioritization. Resubmit
the updated brief and any evaluation after the answer. Preferences can
change in place. A fresh search returns to discovery to assess its effect.
Before commitment, changing the question or constraints reopens structure.
The old pool and its targeted searches stay in the journal. General math
searches remain available without repeating prior explanations. Once a dossier or
branch result exists, changing the objective, constraints or evaluation
requires a fresh run.

### Hand off a decision

Use `Study` when a person or agent might reply in a later session. Omit
any combination of `policy`, `screen` and `audit` to hand those decisions
off. Tools and confirmation stay with the host. This example hands off
only independent audits.

```python
from leanresearch.reviewed import Study

settings = dict(problem=problem, tools=tools, policy=policy, screen=screen)
study = Study(database, run_id, **settings)
result = study.start()  # Once per new investigation

# The host can reopen the same study in another process.
study = Study(database, run_id, **settings)
if packet := study.pending():
    reply = independent_reviewer(packet["stage"], packet["view"])
    result = study.submit(packet["id"], reply)
```

Each call to `start`, `submit` or `resume` returns the host result at the next
pause or completion. Forward only the pending packet to the assigned actor.
The host authenticates replies and keeps the auditor's context independent.
Use one writer per run. There is at most one open request.

- `pending()` reads the saved LangGraph interrupt without running callbacks.
  The packet gives the role, phase, stage, step, view, dispatch time and ID.
  Reviews include required citation groups. If there is no open request,
  `pending()` returns `None`.
- `submit(id, reply)` accepts only the current ID. Keep the ID alongside the
  reply. If a JSON reply fails protocol validation, the actor gets a new ID at the same step
  with the previous answer and error. The rejected attempt stays in the
  evidence. Valid challenges follow the usual research routes.
- `resume()` recovers committed work after a crash. It leaves an open request
  waiting and can advance an explicit pause before confirmation. If the
  journal is ahead of the checkpoint, recover before inspecting or submitting.

Try [the offline handoff](../examples/pending_review.py) with
`python -m examples.pending_review start` and `python -m examples.pending_review pending`.
Use `python -m examples.pending_review --help` for a sample audit reply.
The example has no holdout, so a successful audit ends at `unconfirmed`.

### Policy

For empirical studies, return a `metric_case` in reconnaissance with three short strings explaining
`why` the score fits the objective, a `blind_spot` and an `alternative` that
exposes it. Setting `objective["metric_bound"]` to a finite ceiling or floor
requires this case and a numeric measurement `value`. Equality flags saturation.
In a prompt study, a presentation change preserves the case. Changing the
objective or evaluation clears it before applying any replacement. Resubmit
the case whenever the evaluation includes a bound. After commitment, the
primary metric, tie rule and criteria stay fixed.

The optional `objective["criteria"]` list fixes mandatory numeric conditions
before the run. For example, require a yield gain at three or more sites
in addition to the primary pooled gain.

```json
[{"field": "sites.improved", "op": ">=", "threshold": 3}]
```

Each `field` is a dotted path through dictionaries returned by the trusted
`measure` tool. Use `>=`, `>`, `<=`, `<` or `==` with a finite JSON number.
The runner rejects malformed criteria. Missing or nonnumeric observations
fail the comparison, including booleans and numeric strings.

Implement `policy(phase, view)`. For structured problems the view includes
`objective`, `facts` and `callbacks`, the number of completed workflow callbacks.

| Phase | Return |
| --- | --- |
| `reconnaissance` | `facts` maps short IDs to sourced observations, diagnostics, constraints or open questions. Put tentative explanations in a separate `interpretations` list of strings. |
| `discover` | Return `hypotheses`, request a `search`, or do both. Optionally add `citations` and external `leads`. |
| `prioritize` | Return `next` and `reason`. Promote a hypothesis, select a queued proposal, request `discover` for fresh alternatives, or `finish`. Finish with [ranked directions](#hand-research-to-a-developer), a standalone `nomination` or neither to retain the incumbent. |
| `formalize` | Give the selected `proposal` a precise `domain` and `claim`. Supply `verification` keyword arguments for a required check or an `empirical` explanation of why the question needs observations. |
| `design` | Specify `protocol`, `control` and the exact `inputs` dictionary for the experiment. Review timing, transforms, controls and implementation before execution. |
| `argue` | Return decision `impact`, `route` and cheapest decisive `test`. The current objection is implicit. Omit the test to accept a proposed test on `reconsider` or to reject a proven violation. |

The initial discovery view excludes interpretations and the metric case. For genuine independence,
start a fresh context with only that view. Routes back to discovery can carry
explicit repair feedback. Prioritization sees `interpretations`, `queue`,
`leads`, `completed`, `rejected`, `deferred` and concise `dossiers` summaries.
`completed` holds each reviewed measurement once. Resolve a `result_<id>`
observation here through `completed[id]`. At selection cite the nominee's
`measurement` directly. Other results remain available in `facts` as
observations that may have motivated the nominee.
Promoted entries in the prioritization pool carry only their status. Read
their mechanism from `dossiers[id].proposal.idea`. The full pool remains
available to discovery and in the final state. To nominate a completed proposal,
check `view["dossiers"][proposal_id]["assessment"]["eligible"]`.
Other research stages see the active dossier flattened into the view, with
visible `comments` and `diagnostics`. Raw trial output is loaded by its journal
step. Each reviewed measurement becomes a fact named `result_<id>`.
Use IDs without dots and avoid the reserved proposal names `discover`,
`finish` and, for prompt studies, `clarify`. A revised proposal gets a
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

When the claim is ready, include `formalization` with the fields of
`formalize` in the candidate choice. For an empirical claim with a ready
test, include `design` too. A single `plan` review then checks both, with
audit triggers from both records. A design repair repeats that check.
Revising the claim returns to separate reviews. Required verification always
precedes a separate design. Keep the stages separate whenever the first
answer can change the second.

Only `drift` gets a dossier. At the next choice, inspect the remaining
`shortlist` and `changes` since the last explicit ranking. These are journal
references for new evidence, objections, findings and failures. If the order
still holds, choose `noise` with its own `reason` and `falsifier`, omitting
`shortlist`. When something material changes, explain what changed in `reason`
and supply a replacement shortlist drawn from the whole untested pool.
Including a parked ID reactivates it. The policy judges significance. The
runner permits a new order after new evidence or when the list is empty.
There is no separate reranking callback.

A structured problem with already specified experiments can use `proposals`
containing `id`, `idea`, `observation`, `prediction` and `falsifier` in discovery.
This creates queued dossiers immediately. Once a pool exists, add new ideas
as hypotheses.

#### Opportunities

Attach an optional `opportunities` list to a discovery response with hypotheses,
a screen, audit, measurement or diagnostic. Structured problems also accept
opportunities in reconnaissance. An observation can motivate several distinct
questions. Preserve the contrast while its cause remains uncertain.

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

Discovery sees open contrasts and fact IDs. When `next="discover"` targets an
accepted challenge via `comparison.opportunity`, `feedback` adds the selected
opportunity and objection IDs, kind, alternative, prediction, approved test
and reason to act now. Initial discovery and other opportunities stay blind.
To promote one, add `"opportunity": "split"` to one or
more new hypotheses with the same `observation` in a discovery batch. The
opportunity records their IDs. A batch of duplicates leaves it open.
Initial guided discovery settles these links together when it finishes,
so intermediate lookups cannot reveal a match through the opportunity list.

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
  "assumptions": "Require finite variance. Compare independent and correlated increments to test sensitivity to independence.",
  "impact": "changed",
  "reason": "Add correlated increments as a control before attributing drift to the mean."
}]}
```

Use `changed`, `confirmed` or `citation_only`. State the premises and how to
check them in `assumptions`. Direct proposals use one `citation` without
`hypothesis`. The plural `citations` list belongs to discovery replies.
Do not cite an irrelevant result. A proposal can proceed without a lookup.

Ranking sees all leads, including external notes. Once a proposal is active,
its `leads` come only from its own validated citations and the corresponding
journal hits. Independent audits still omit `leads`. When formalizing a
proposal, including in an inline plan, test the material premises or state
how they limit the claim. A citation by itself does not verify a premise.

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
| `verification(**kwargs)` | Return the exact `checked` statement and domain alongside `mode` and `status`. Use `prove` and `proved` for guarantees, `compute` and `checked` with a finite numeric or nonempty text `value` for computations. Empirical feasibility checks can use `exists` and `feasible`. |
| `experiment(**inputs)` | Run the approved design on development data. Return a nonempty result record, ideally with reproducible predictions or an immutable artifact handle. |
| `measure(view)` | Score `result` against the original objective. Return `baseline`, `metric`, candidate `value`, baseline `reference` and boolean `meets_rule`. Include coverage and material uncertainty. |
| `diagnostic(view)` | Optional. Inspect `comment` and reuse the development `result` and `measurement` to return a nonempty dictionary of secondary observations. Enforce a small runtime bound in the adapter. |
| `counterexperiment(view)` | Optional. Run one named, host-approved experimental control on development data. Return a nonempty observation record. Charge the study budget and enforce the runtime limit in the host. |
| `pilot(view)` | Optional. Use `concern` and `stage` to run a small discriminating check. Return a nonempty record. Bound its cost inside the tool. |

Generate `checked={"claim": ..., "domain": ...}` from the parameters used
to build the formula or compute the result. Never copy a policy's claim
onto a solver response. The runner compares both strings exactly and
blocks mismatches before an experiment. A mismatched response remains
in the journal. It cannot certify or refute the candidate. The trusted adapter is responsible
for the correspondence between these strings and the executable check.
An unverified empirical hypothesis needs the `empirical` explanation instead.

## Review levels

Implement both `screen(stage, view)` and `audit(stage, view)`.
Return one integer `level` and dotted `refs`.
Use the lightest action justified by the evidence. Typical reviews use levels
0–2 for hypotheses, 0–3 for experiments and evidence, and 0–4 at selection.
A concrete objection or demonstrated violation can interrupt any stage.
At [handoff](#hand-research-to-a-developer), objections return directly to
prioritization.

| Level | Additional fields | Effect |
| --- | --- | --- |
| 0 Observe | Optional `concern` | Continue. A silent comment stays out of later prompts. |
| 1 Advise | `claim`, `concern` | Surface the comment to later stages. Continue. |
| 2 Qualify | `claim`, `concern` | Continue with an open limitation. Revisit at selection. |
| 3 Diagnose | `claim`, `concern`, `diagnostic` | Request a cheap secondary check at plan, experiment, evidence or selection. |
| 4 Challenge | `concern` | Pause for a targeted argument. Evidence may answer the objection. |
| 5 Block | `concern` | Require repair, deferral or rejection for a demonstrated violation. |

For levels 0–3, cite both sides and describe the concrete comparison in a
nonempty `check` string. At the evidence stage also classify the proposal's
`prediction` as `supported`, `refuted` or `unresolved`. A level 4 or 5 needs
a specific reference supporting the objection. The runner checks that
references resolve. The reviewer judges scientific relevance.

| Stage | Example references |
| --- | --- |
| `hypothesis` | `["facts.site_variation", "verification.status"]` |
| `plan` | `["facts.site_variation", "formalization.claim", "design.inputs"]` |
| `experiment` | `["formalization.claim", "design.inputs"]` |
| `evidence` | `["objective.metric", "measurement.value"]` |
| `selection` | `["objective.success", "measurement.value"]` |

Cite the motivating fact and use `formalization.claim` for empirical hypotheses.
A design may cite `design.protocol` and evidence may cite `objective.success`.
A refuted required guarantee or a changed baseline or metric goes directly
to repair. The tool step records the block before any review or diagnostic.
An unknown required check remains inconclusive.

You can replace `"level": 0` with `"verdict": "PASS"` or `"level": 4` with
`"verdict": "CHALLENGE"`. Keep the other fields for that level. When a decision
requires missing evidence, `{"verdict":"INCONCLUSIVE","concern":"..."}`
requests a bounded pilot. The same reviewer can reconsider once and must cite
`pilot.<field>` to advance. No pilot or continued uncertainty means deferral.

### Challenging the metric or direction

Address relevant `view["focus"]` entries in `check`.

- `metric` shows the case, reasons and ties. Check fit before experimenting,
  at a tie or bound and at nomination. At a declared bound, selection levels
  0–1 require a `diagnostics.<id>.<field>` citation. Use level 2 to limit
  the claim or level 3 to request a check.
- `direction` shows repeated families, shortlisted mechanisms and queued ideas.
  At nomination and explicit direction reviews it includes parked and other
  available ideas. If all completed experiments (at least two) share one
  declared family and untested ideas remain, cite one
  `focus.direction.untested.<id>` when approving selection. Explain why it
  can wait in `check` or `counterevidence`.

For a decision-changing alternative, attach a `challenge` object to level 4.
Supply `kind` (`metric` or `direction`), `alternative`, distinguishing
`prediction`, cheapest decisive `test` and `why_now`. Cite underlying evidence
in `refs`. In `argue`, answer the proposal in the latest comment.

### Independent audits

Pass an `audit` callback distinct from both `screen` and `policy`. The host
must give it a fresh context. Keep reviewer hints out of experiment code
and designs. The runner rejects structured reviewer metadata, but cannot
isolate shared memory or detect instructions hidden in prose.

The auditor sees earlier evidence without the current screen's verdict or
comment. These conditions trigger an audit of an advancing screen.

- Set the optional `family` in `formalize` to a stable string to audit the first advancing hypothesis in each family.
- A `design.control` different from `objective.baseline` triggers an experiment audit.
- Declare other material changes in `review_triggers` on a `formalize`, `design`, `measure` or `screen` response. Use a list drawn from `new_family`, `methodology`, `transformation`, `control`, `measurement`, `direction`, `isolation` and `extrapolation`. Use `measurement` for suspected metric mismatch and `direction` for a neglected mechanism. Automatic focus hints alone add no calls.

The runner samples other advancing screens at `audit_rate` (default 0.1).
Run ID and callback number fix the sample across restarts. Setting the rate
to zero disables only sampling. Audits follow the same review levels and
repair routes as screens. Journal entries of kind `audit` record
`data.triggers` and `data.elapsed_ms` for tracking reviewer workload.
`data.screen_step` links to the preceding screen where applicable. If the
auditor challenges a metric or direction flagged by the screen, the researcher
and rechecking auditor can still cite the same `focus` evidence. At selection
both can cite the same named `requirements` throughout the exchange.
If an audit challenges a stage, a repair must pass another audit at that
stage even when the revised submission no longer carries the trigger.

Use `result["audit_summary"]` to compare reviewer overhead and interventions
across runs. It reports committed calls, elapsed milliseconds, counts by
trigger, challenges routed to argument and changes to a screen's prediction
classification. One call can have several triggers. Inspect the linked
reviews to tell whether a disagreement improved the decision.

### Reading an assessment

The final evidence review and the selection audit record `data.assessment`
in the journal. For example, yield improved at three of four sites. The pooled
gain met the decision rule but the proposal predicted gains at every site.

```json
{
  "valid": true, "prediction": "refuted", "eligible": true,
  "criteria": [
    {"field": "sites.improved", "op": ">=", "threshold": 3, "actual": 3, "passed": true}
  ]
}
```

Validity starts as `null`. It becomes `true` on accepted evidence or `false`
on a demonstrated design or measurement violation. A repair clears the old
assessment until the replacement evidence has been reviewed.

Eligibility requires a valid experiment, a true `measurement.meets_rule`
and a pass on every fixed criterion. Two improved sites would make this result ineligible even
with a higher pooled gain. Keep valid negative results for future decisions.
A refuted prediction limits the claim even when the candidate remains eligible.

### Diagnostics and selection

For example, the experiment reviewer can ask for a breakdown while approving
the original design.

```json
{
  "level": 3,
  "refs": ["formalization.claim", "design.inputs"],
  "check": "Both arms cover the same four sites and retain site IDs for paired comparisons.",
  "claim": "The treatment improves yield at every site.",
  "concern": "Large gains at one site could hide losses elsewhere.",
  "diagnostic": {
    "measurement": "Compute the treatment minus control yield within each site.",
    "if_supported": "Report consistent gains at the observed sites.",
    "if_refuted": "Restrict the conclusion to pooled yield and name the exceptions."
  }
}
```

State the rival explanation in `concern`. A regular diagnostic operates on saved
development outputs. Its optional `diagnostic.inputs` select groups or contrasts.
Reject unsupported requests. A refit or a different candidate needs its own experiment.

If existing evidence cannot distinguish the rival and an inexpensive control could
change the decision, an empirical reviewer can use the same level with a named
counterexperiment. For example, a host with a synchronized instrument replay
might offer `bypass` in the facts or design. The reviewer supplies the following
object in `diagnostic`, alongside the usual level 3 fields.

```json
{
  "counterexperiment": "bypass",
  "measurement": "Compare the time of each trough with and without the logger on identical pulses.",
  "if_supported": "If only the logger path lags, check the logger before replacing the probe.",
  "if_refuted": "If the direct path lags too, investigate the probe independently."
}
```

Register `tools["counterexperiment"]` only when the host supports controlled
trials. The callback reads `view["comment"]["diagnostic"]["counterexperiment"]`.
The name must be an identifier. No parameters or reviewer programs are accepted.
Dispatch only to known functions authorized for this dossier. Reject unknown names.
Keep the control fixed and use the same isolated worker and budget as other
experiments. Use the journal step for idempotent execution across crashes.
See the [small paired replay](../benchmarks/objections.py).

If no feasible comparison can settle a secondary claim, qualify it. A contradiction
of a required condition warrants a challenge even when the primary score passes.
Preserve the observation that passed.

A design request runs after primary measurement and before evidence review.
An evidence request runs after that review. The callback receives the original
request as `view["comment"]`. Both kinds share one diagnostic slot per stage
on the current measurement. The first request with a registered tool runs.
Extra requests remain open. A missing tool or failure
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

Every eligible nomination calls `audit("selection", view)` before freezing,
even with no open comments. The journal records the `nomination` trigger.
There is no selection screen. Abstaining skips this audit.

The auditor sees the nominee's numeric checks in `criteria`, the prior
comparison and references in `evidence`, feedback and visible comments.
The view omits the nominee's assessment, proposed verdict and
`selection_reason`. Each other completed ID in `alternatives`
maps to its `proposal`, `measurement`, `assessment`, `comments` and `diagnostics`.

Every selection packet includes `requirements`, even when the evaluator
runs outside the study. It contains the original `objective`, `acceptance`, `constraints`, an
`implementation` question and each additional condition from the problem's
optional `requirements` mapping of unique IDs to statements. Put separate
obligations under separate IDs. Encode measurable rules as numeric criteria
whenever possible. For example, count individual regressions in `measure`
and require `{"field":"regressions","op":"==","threshold":0}`.

An approval must include one entry in `checks` for every ID. Return the
exact `statement`, boolean `passed: true`, a concrete `check` and nonempty
`refs` for each one. For example, an acceptance check could read

```json
{"statement": "Reduce mean error.", "passed": true, "check": "Mean error fell from 5 to 3 on the same cases.", "refs": ["measurement.reference", "measurement.value"]}
```

| Condition | Required evidence |
| --- | --- |
| Acceptance | Cite `measurement.value` and `measurement.reference`, or `verification.status` for proof and `verification.value` for computation. |
| Objective, constraints and named requirements | Cite observations, design, measurements, diagnostics, verification or results that establish the condition. |
| Implementation | Check that someone can reproduce the method and test it from the handoff. Cite `design.protocol` with inputs, model or idea for an experiment, or `formalization.model` and `formalization.replay` for direct evidence. |

Challenge missing evidence and block a failed requirement. Qualify only
secondary claims. The runner enforces the structured checks, exact statements,
references and numeric criteria. Explicitly qualifying a required
statement, its ID or its canonical path prevents approval. The independent reviewer must judge the
meaning of prose, including paraphrases, and whether the method, assumptions
and replay details are sufficient. Reject unfamiliar conditions in fixed
adapters until an appropriate test is available.

To approve at levels 0–2, name the strongest `rival` from `alternatives`
and cite a field from its measurement. Use `null` when there is no rival.
Explain the comparison in `check`, the strongest
`counterevidence` and the defensible `scope` in nonempty strings. Answer
each unresolved comment once in `responses` (default `[]`). For
example, suppose a study has one open comment with ID 22. This excerpt
shows the comparison and response fields. Include the checks above in
the same reply.

```json
{
  "level": 0,
  "refs": ["objective.success", "measurement.value", "alternatives.standard.measurement.value"],
  "check": "Pooled yield rose by 6% against control versus 4% for standard. Three sites improved.",
  "rival": "standard",
  "counterevidence": "Yield fell at the northern site.",
  "scope": "Higher pooled yield across the four observed sites.",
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

### Selective repair

| Route | Effect |
| --- | --- |
| `proceed` | For level 4 only, explain the answer in `reason` and cite the same `refs` required to advance. An independent auditor reviews the answer before work can advance. |
| `reconsider` | Accept a level 4 metric or direction challenge at evidence or selection with the same fields as `proceed`. Preserve the experiment and open an opportunity. Evidence still needs an audit. Renomination must address the open selection objection. |
| `formalize` | Revisit the claim, then repeat applicable checks. |
| `design` | Keep the reviewed claim. Replace the design and discard any downstream results from consideration. |
| `measure` | Rescore the recorded experiment without running it again. |
| `discover` | Reject the current proposal and request alternatives with feedback. Preserve independent proposals. |
| `reject` or `defer` | Record the disposition and reprioritize. |

Only discovery introduces new proposals. A reviewer can suggest a comparison
without committing the study to it. When returning to an earlier stage for
repair, the affected callback receives `feedback`. Earlier stages cannot jump past
their own review. Prior evidence stays in the journal. Open claims survive
repair. A reopened score leaves the fact set. A proposal citing that exact
score as its motivating observation is deferred, as are its dependents.
Searches tied to withdrawn observations stay in the journal. A new measurement
under the same fact ID needs a fresh lookup to support a citation. Unrelated
searches and proposals remain available. A redesigned experiment needs a new
diagnostic request for its new inputs. Remeasuring repeats only the current
design check. A selection diagnostic applies only to its original score.

## Stopping and recovery

The policy must decide when to `finish`. There is no callback limit or reserve.
Stop when the decision is supported, more tests cannot change it or an
external resource limit applies. A policy that keeps requesting work can
run indefinitely. Enforce tool timeouts and experiment limits in adapters.
Compare search counts, elapsed time, tokens and compute separately.
When migrating a caller, remove the `budget` argument and replace any logic
using `remaining` with an explicit stopping rule.

A failed diagnostic leaves its concern open. A failed search returns to
discovery after the requested lookups. Other tool exceptions defer the
active candidate. Invalid inline policy records and exceptions in the policy
or reviewers end the study with `failed`. Invalid inline reviews also end a
study by default. [Interactive correction](#correct-a-review) lets the same
reviewer resubmit at that step. A nomination without an evaluator is
`unconfirmed`. A separate `confirm(step)` receives only the frozen
experiment or verification record and returns a boolean `accept` in a
record. Check direct results independently, for example by enumeration.
Before confirmation and export the runner compares the reviewed plan,
evidence and selection with the saved checkpoint and journal. Cited declarations
and recorded premises must match their sources. A transferred citation also
requires an exact match on observation, mechanism and prediction. Each completed
diagnostic must match its request and latest result. Remeasurement invalidates
prior results even when the same comment requests a new check. Rejection,
malformed output or an evaluator exception retains the incumbent. Confirmation
never feeds back into the queue.

Use one writer and a trusted SQLite file. Start new studies with a fresh run ID.
Set `pause=True` to stop before confirmation. Use `resume=True` with the same
database, ID and setup after a pause or interruption. The runner retains the
original pause setting and reuses committed responses. If a submission fails
after LangGraph saves the reply, call `resume()` before inspecting the pending
request, submitting another reply or importing findings. An interrupted
callback can repeat before its evidence commits. Pin code and data yourself,
and make costly jobs restartable. Resume older checkpoints in their original
Git checkout. Input projection cannot isolate external memory shared by callbacks.

### Branch from a checkpoint

Use the [offline example](../examples/branch_study.py) to compare two
choices after one discovery pass. Run `python -m examples.branch_study`.
Adding one to each reading scores 3 total absolute error. Adding half a
unit scores 4. Repeating the previous reading scores 5. All three scores
cover the same four transitions.
The parent initially favors damping to limit overshoot. After comparing
both branches it retests the full drift. Repeating the test on the same
trace gives no independent confirmation.

The [policy can request the comparison](#let-the-policy-choose-when-to-branch)
or the host can create branches directly. On an existing `Study`, inspect
what the policy could see before its first prioritization decision, then
give another policy the same choice.

```python
point = next(p for p in study.history() if p["next"] == "prioritize" and p["forkable"])
snapshot = study.inspect(point["id"])
print(snapshot["view"]["hypotheses"], snapshot["view"]["queue"])

branch = study.fork(point["id"], "alternative", policy=other_policy)
result = branch.resume()
print(result["nomination"], result["branch_timing"])
```

- `history()` lists checkpoints oldest first. Use the checkpoint ID. One
  parallel batch can advance several callback steps and a correction can
  reuse a step.
- `inspect(id)` reads the saved host state and computes summaries through
  that checkpoint only. A forkable decision includes the actor's `view`.
  Historical inspection excludes active request IDs and confirmation data.
  Keep the full snapshot with the trusted host.
- `fork(id, run_id)` requires a fresh run ID in the same SQLite database.
  It copies the journal through the checkpoint, retaining citation numbers,
  and seeds a new LangGraph thread. These operations execute no callbacks.
  Branch at a policy or review decision. Tool execution, pending corrections,
  freezing and confirmation are ineligible.

The branch inherits the policy unless you supply another one. Pass
`policy=None` to hand decisions to an external agent. Call `resume()` on
the new study to begin. Any external request gets a fresh ID. To continue
in a later session, reopen the child ID with its policy, reviewers, tools
and settings, omitting `confirm`. Callback code, files and agent memory
remain the host's responsibility.

The original study keeps exclusive use of its confirmation evaluator.
Every branch still audits nominations and stops at `unconfirmed` for an
approved candidate. Treat branches as related exploratory paths. A shared
history cannot count as independent evidence.

`result["spec"]["origin"]` names the parent run, checkpoint, inherited
callback count and root run. The root ID keeps sampled reviews consistent
at matching steps. `timing` covers the full path and `branch_timing` covers
only attempts after this fork.

### Run branches in parallel

Fork once per alternative from the same decision. The host chooses how
many branches may run at once. The default is two.

```python
from leanresearch.reviewed import run_branches

branches = [
    study.fork(point["id"], "baseline", policy=baseline_policy),
    study.fork(point["id"], "alternative-model", policy=alternative_policy),
]
results = run_branches(branches, max_concurrency=2)
for run_id, result in results.items():
    print(run_id, result["status"], result.get("nomination"))
```

The runner checks that the children have distinct run IDs, share a database
and come from the same parent checkpoint before starting any work. It returns
the current result for each child in input order. There is no automatic
ranking or transfer of evidence back to the parent.

- A child with a pending request yields its worker. Answer through that
  child's `submit()`. For a pending inline review correction, call the
  child's `resume()` when the reviewer is ready.
- A worker exception returns `status="interrupted"` and a `reason` for that
  child. Other branches can finish. Fix the cause and call `run_branches`
  again with the same studies. After a restart, reopen the saved children
  by run ID. Completed work, including a terminal `failed` result, stays
  complete. A callback interrupted before its evidence commits can run again.

Use one writer per run ID. Each branch starts with a fresh Python context.
Pass dependencies explicitly to callbacks. Workers share a process and
callback objects, so use thread-safe tools, separate output files and a
fresh `z3.Context()` for each verification. Use `max_concurrency=1` for tools
bound to the calling thread. Search concurrency applies within each child.

### Bring branch evidence back to a decision

While the parent is waiting at the discovery or prioritization decision
where you forked, choose which finished children to include. This example
uses the two branches above with an external parent policy.

```python
updated = study.aggregate(["baseline", "alternative-model"])
packet = updated["pending"]
for key in updated["branch_facts"]:
    observation = packet["view"]["facts"][key]
    print(key, observation["source"]["run_id"], observation["value"])
```

`aggregate` reads the saved runs by ID and resumes the parent. Each child
must have finished successfully with new reviewed evidence. The runner
checks the plan, citations, verification, diagnostic results and evidence review
behind each new finding. The whole import is rejected if a child is missing,
unfinished, unrelated, stale or inconsistent with its journal. Include late
siblings while the same decision is still open, even when another import
has refreshed the request since the fork. Repeating
a successful import there preserves its facts and request ID. After a crash,
reopen the parent and call `resume()`.

New evidence replaces the open request at the same step. Use the new ID.
The next committed response records the observations in
`data.branch_evidence`. Before the response, the checkpoint holds them.
At prioritization, `changes` lists the new fact IDs under
`{"kind": "branch_evidence", "facts": [...]}` until the next explicit ranking.
Discovery can use an ID as a hypothesis's `observation`. A challenger can
cite a value such as `facts.branch_2_1.value`. Withdrawing a source also
withdraws findings and hypotheses that depend on it.

Each exploratory fact identifies the child, fork, proposal and evidence
steps. A direct finding cites the verification step and carries the checked
claim, domain, status and any computed value. Use neutral branch IDs because reviewers see them.
An empirical fact includes the idea, protocol, score, baseline, rule outcome and any
numeric criteria. Losses are included. Scores and reference values must be
numbers or nonempty strings, such as exact fractions.
Raw trials, review verdicts and nominations stay in the child. Shared history
is counted once. The parent still needs its own evidence and audit to
nominate a candidate.

### Let the policy choose when to branch

Set `exploration_concurrency=2` on `Study` or `run_reviewed` to let a
`prioritize` response request a comparison. The default keeps this option
off. A positive integer limits simultaneous workers. Use one for thread-bound
tools. The same [worker and search limits](#run-branches-in-parallel) apply.

When independent tests could change which idea to pursue, return `explore`
and explain the comparison. Otherwise use the ordinary `next` decision.
For example, a policy with two untested hypotheses could return

```json
{
  "reason": "Compare tracking error and overshoot before choosing a rule to retest.",
  "explore": [
    {"next": "full", "falsifier": "Full drift fails to beat repeat."},
    {"next": "damped", "falsifier": "Damping fails to beat repeat."}
  ]
}
```

- Choose at least two distinct queued proposals or untested hypotheses.
  Supply a falsifier for each hypothesis. Each choice can include the usual
  inline claim and design. A required proof still precedes design. Include
  any required opportunity comparison and diagnostic impacts at the top level.
- The runner validates the entire request, saves it and starts one child
  per choice. Each child records the assigned choice without another policy
  call, follows the normal checks and repairs, then stops when that candidate
  closes. Children cannot launch more comparisons or nominate a winner.
  A fork made after a comparison can read the prior outcomes under
  `view["exploration"]` with `max_concurrency=0`.
- The parent keeps its queue and shortlist. At the next priority decision,
  `view["exploration"]["outcomes"]` maps each attempted ID to its child run,
  request step, status and any final verification status. If
  `needs_follow_up` is true, inspect the child journal for open concerns
  and diagnostics. Withdrawing the motivating observation removes the
  outcome from the live view and preserves its journal record. Reviewed scalar
  measurements become [exploratory facts](#bring-branch-evidence-back-to-a-decision).
  Rejected, deferred, failed or unsupported results supply no score.
  The parent can choose another comparison with fresh IDs, run its own test
  of an explored candidate, return to discovery or stop.

If a child needs a reply or recovery, the parent returns `status="paused"`
and `branches` keyed by child run ID. Answer the child's request on that
study, then call `parent.resume()`. Reopen a child with the parent's
callbacks and settings, omitting `confirm` and `exploration_concurrency`.
Use the child's `resume()` for an inline reviewer correction. Resuming the
parent reuses completed siblings and recovers interrupted work. An inspection
lists the planned `branch_ids` without executing them.

### Parallel search and recovery

Return a [list of search requests](#search-before-choosing-a-proposal) in
one discovery decision. The reviewed runner runs up to two built-in
Lean Finder lookups concurrently. A registered `tools["search"]` runs on
the host thread by default. Both `Study` and `run_reviewed` accept
`search_concurrency=1` for serial execution or a higher positive integer
for a thread-safe source. Reopen a study with the same settings.

Each distinct query gets an independent LangGraph task in parallel mode.
The host journals the results in request order and gives discovery the
whole batch, including failures. If two decisions ask the same question
after trimming whitespace, they share the read within that batch. Both
steps remain citable for their respective observations. The later row
records `data.shared_step` and the original row carries the timing.

After an interruption, `study.resume()` or `run_reviewed(..., resume=True)`
reuses persisted task results even if the journal stopped partway through
the batch. A lookup can repeat if neither its result nor its journal row
was saved. Experiments and reviews remain sequential.

### Retry safe searches

Both entry points default to `search_attempts=1`. Set `search_attempts=2` for
one LangGraph retry per distinct lookup on a timeout or connection failure. Enable this only
when repeating the lookup is safe, including for a registered search tool.
Offline misses and malformed replies return directly to discovery. Experiments,
reviews, confirmation and journal writes never receive this retry policy.

Earlier failures and their timings appear in `data.retries` on the same
step. Exhaustion leaves the final error for discovery. A crash during an
unfinished lookup can reset its attempt count.

### Read callback costs

`result["timing"]` groups completed attempts by phase, including rejected
answers and search retries. The journal stores Unix timestamps and durations
in `data.timing`. Local execution measures time inside the callback adapter.
The gap between retries counts as waiting. Phase totals sum individual
attempts, so overlapping searches can add up to more than the elapsed
time for the batch.

For external requests, turnaround runs from dispatch until submission,
including time while the host is offline. Supply `execution_ms` to
`study.submit(id, reply, execution_ms=...)` when the worker measured its
own duration. Waiting is the remaining time, including transport. If any
worker duration in a phase is missing, its aggregate execution and waiting
times are `None`. Total turnaround remains available. The audit summary
includes external turnaround once the review commits. These measurements
exclude open requests, checkpoint overhead outside calls and final confirmation.

### Correct a review

Set `interactive=True` at the start of a study and on resume when the host can
ask a reviewer for corrections. A malformed JSON-compatible reply from
`screen` or `audit` returns `status="paused"` with a `pending_review`. A valid
challenge still goes to argument. A pause before confirmation has no
`pending_review`.

```python
settings = dict(
    objective=objective, policy=policy, screen=screen,
    audit=independent_reviewer, tools=tools, interactive=True,
)
result = run_reviewed(database, run_id, **settings)
if pending := result.get("pending_review"):
    view = pending["view"]
    fact = view["proposal"]["observation"]
    print(pending["phase"], pending["step"], pending["attempts"][-1]["error"])
    print(fact, view["facts"][fact], pending["required_refs"])
```

Send only the pending packet to the original reviewer. For example, a new
result can change priority while the hypothesis still needs a citation to
`facts.initial`. Give the reviewer the error and let them decide how to respond.

- Use `run_reviewed(database, run_id, resume="inspect", **settings)` to
  recover the packet after a restart without calling the reviewer.
- Once the callback can return the replacement, use
  `run_reviewed(database, run_id, resume=True, **settings)`. It receives the
  same view. Another invalid reply pauses again. If a crash left a committed
  reply ahead of the checkpoint, resume to recover it before inspecting.

`leanresearch.dossier.pass_references(view)` gives the same base citation
groups before submission. For an advancing review, cite one path from each
group. The [selection rules](#diagnostics-and-selection) also apply.

The SQLite checkpoint saves each rejected reply and error while paused.
After correction, the journal stores them in `data.invalid_attempts` on
the single committed review. The callback index and experiment references
stay fixed. Audit time includes rejected attempts. Rejected comments,
opportunities and verdicts never enter the dossier.

### Further checks

Run the [blind screening exercise](../benchmarks/screening/README.md) to
evaluate a reviewer independently of the research policy. For integration tests
with LangGraph installed, run `.venv/bin/python -m unittest -v tests.test_graph tests.test_gauge_graph`.

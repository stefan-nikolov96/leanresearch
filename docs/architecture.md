# Where to change behavior

[The gauge example](../examples/gauge.py) is a runnable integration example. The agent decides whether to search, check a claim or run an experiment next. Each operation can run independently.

| Change | Entry point | Invariant to test |
| --- | --- | --- |
| Explore mathematical leads | [finder.py](../src/leanresearch/finder.py) · `find`, `history` | Preserve each distinct type and its ranked sources across a partial failure. Expansion and related declarations stay local. |
| Ask a solver question | [reasoning.py](../src/leanresearch/reasoning.py) | Keep refutation, infeasibility and uncertainty distinct. Return an optimal witness only when it attains a checked bound. |
| Reuse local evidence | [memory.py](../src/leanresearch/memory.py) · `recall` | Stay within the selected projects, check references and distinguish hypotheses from observations and curated lessons. |
| Analyze measurements | [comparison.py](../src/leanresearch/comparison.py) · `compare` | Keep the requested baseline, avoid reruns and flag incompatible conditions before interpreting deltas. |
| Use direct tools | [research.py](../src/leanresearch/research.py) · [guide](tools.md) | Keep agent choices independent of the graph. Use the same catalog, pin inputs and journal the execution before reusing a result. |
| Explore independent experiments | [exploration.py](../src/leanresearch/exploration.py) · [guide](tools.md#optional-parallel-exploration) | Preserve committed results across worker failure and process restart. Charge all starts to the same budget. Review one slot without revealing its siblings. |
| Retrieve a Lean declaration | [discovery.py](../src/leanresearch/discovery.py) · `search`, `match` | `search` replays an exact hit and queries Lean Finder on a miss unless offline. `match` reranks saved hits locally. `trial_search_many` deduplicates a batch. `trial_search` logs attempts, including empty results and failures. Preserve the source query, rank and signature. |
| Resolve a precise claim | [verification.py](../src/leanresearch/verification.py) · `check`, `replay` | Check the premises first. Keep an undecided result distinct from a refutation. |
| Compare forecasting rules | [experiments.py](../src/leanresearch/experiments.py) · `backtest` | Every candidate sees identical origins and history. Pool errors by observation count. Maintain exact arithmetic when requested. |
| Manage research across repositories | [config.py](../src/leanresearch/config.py) · [workspace.py](../src/leanresearch/workspace.py) | Register before dispatch, reuse the same run on resume, pin each search response, and keep deliverables under the selected root. |
| Review past work | [outcomes.py](../src/leanresearch/outcomes.py) | Keep feedback out of participant views. Count committed work without duplicating copied branch history or inferring unobserved results. |
| Organize research | [projects.py](../src/leanresearch/projects.py) · [Project](projects.md) · `catalog` | Group investigations by problem. Pass only the selected problem to the workflow. The policy never reads the catalog. |
| Resolve an open request | [framing.py](../src/leanresearch/framing.py) · [Prompt intake](reviewed.md#start-from-a-prompt) | Preserve the decision and answer. Keep original observations separate from later retrieval. A preference change can reuse prior work. A committed evaluation stays fixed. |
| Interpret the problem and check each requirement | [requirements.py](../src/leanresearch/requirements.py) | Bind the verifier to the exact claim and domain. Require cited findings for all mandatory conditions within the selection audit. |
| Hand research to a developer | [checkpoints.py](../src/leanresearch/checkpoints.py) · [Research handoff](reviewed.md#hand-research-to-a-developer) | Preserve the audited order, reviewed measurements and next tests. A valid loss can guide development. Keep confirmation sealed. Live and read-only exports must agree. |
| Confirm and export a solution | [solution.py](../src/leanresearch/solution.py) · [Solution proposal](reviewed.md#read-the-solution-proposal) | Keep a single objective in the checkpoint. Live results and read-only export must agree on the confirmed candidate, latest evidence and qualifications. Keep holdout details private. |
| Save evidence | [journal.py](../src/leanresearch/journal.py) · `Journal` | Preserve run isolation, insertion order and exact fractions across SQLite and JSON. |
| Connect a host | [reviewed.py](../src/leanresearch/reviewed.py) · [Study](reviewed.md#hand-off-a-decision) · [run_reviewed](reviewed.md#connect-an-agent) | Inline and external actors receive the same evidence and follow the same research rules. |
| Route a decision | [protocol.py](../src/leanresearch/protocol.py) | Apply a response to a working copy without I/O. Require evidence before advancing, invalidate only dependent work and audit every handoff or nomination. |
| Project evidence | [context.py](../src/leanresearch/context.py) | Keep priors out of initial discovery and screen verdicts out of independent audits. Only the trusted host gets the full result. |
| Execute or recover work | [runtime.py](../src/leanresearch/runtime.py) | Reuse committed responses at the original step. Share a lookup across matching queries while keeping each request citable. Keep journal writes serial. |
| Pause, retry or confirm | [graph.py](../src/leanresearch/graph.py) | Match the checkpoint and interrupt ID. Replay search tasks in their original order, retry only opted-in reads and freeze the choice before confirmation. Keep LangGraph optional. |
| Inspect or fork a study | [checkpoints.py](../src/leanresearch/checkpoints.py) | Use the saved state and evidence through its callback count. Commit the new thread and journal together. Exclude later task writes and confirmation. |
| Run branches in parallel | [reviewed.py](../src/leanresearch/reviewed.py) · [run_branches](reviewed.md#run-branches-in-parallel) | Validate a common origin before dispatch. Keep one writer per run and read each child's current checkpoint on every call. Preserve sibling progress across pauses and failures. |
| Let a policy request a comparison | [protocol.py](../src/leanresearch/protocol.py) · [explore](reviewed.md#let-the-policy-choose-when-to-branch) | Validate every choice before dispatch. Persist the plan, derive child IDs from its checkpoint and return to prioritization once. Keep the parent shortlist intact and each child on its assigned candidate. |
| Bring measurements back to the parent | [findings.py](../src/leanresearch/findings.py) · [Study.aggregate](reviewed.md#bring-branch-evidence-back-to-a-decision) | Use reviewed evidence produced after the fork. Refresh the decision and preserve provenance without granting nomination rights. Withdraw dependent observations when their source is withdrawn. |
| Measure callback time | [telemetry.py](../src/leanresearch/telemetry.py) | Count every timed attempt once across restarts. Preserve unknown worker durations. |
| Preserve research opportunities | [opportunities.py](../src/leanresearch/opportunities.py) | Keep sourced contrasts separate from the queue. Only discovery promotes them. Withdraw invalidated evidence and require a comparison when choosing among open directions. |
| Shortlist hypotheses | [hypotheses.py](../src/leanresearch/hypotheses.py) | Preserve sourced ideas and their relationships. Promote one idea at a time. Offer journal references for changed evidence when choosing the next test. |
| Track a research dossier | [dossier.py](../src/leanresearch/dossier.py) | Keep comments local to a proposal. Preserve open qualifications through repair and link diagnostic conclusions to the original evidence. |
| Check numeric criteria | [criteria.py](../src/leanresearch/criteria.py) | Validate thresholds before the run. A missing measurement or failed comparison rules out nomination even when the primary score improves. |
| Route independent audits | [challenger.py](../src/leanresearch/challenger.py) | Flag metric limitations and repeated families within existing reviews. Audit declared changes, reproduce sampling across restarts and expose completed rivals and untested mechanisms at selection. |
| Expose commands | [__main__.py](../src/leanresearch/__main__.py) | JSON goes to stdout. Failures produce a nonzero exit. Exercise the installed command with `make verify`. |

## Evaluating the toolkit

[Current skill assignments](../benchmarks/skills.py) freeze the skill-only control from Git and stage the autonomous guide and references for B. The [host](../skills/benchmark-leanresearch/SKILL.md#compare-a-and-b) isolates access to tools, prior work and evaluation inputs.

The historical [gauge benchmark](../benchmarks/gauge/README.md) pairs a skill-only agent (A) with the same agent using the toolkit and reviewed workflow (B). [Preparation](../benchmarks/gauge/prepare.py) separates the workspaces and names the treatments in the assignment file. [Collection](../benchmarks/gauge/collect.py) includes missing submissions and produces a review queue without arm labels or journals. [Evaluation](../benchmarks/gauge/evaluate.py) checks submissions against the [oracle](../benchmarks/gauge/oracle.py) and matches B's measurement to its frozen nomination. Replay requires explicit opt-in.

The [screening exercise](../benchmarks/screening/README.md) separates reviewer judgments from model performance. Keep the answer key out of the reviewer packet.

The [objection exercise](../benchmarks/objections.md) compares one evidence decision per case. Check the reviewer’s proposal separately from the control actually run through the diagnostic stage.

Keep the reference calculations independent. The oracle computes errors from integer hundredths and sensitivity from cube corners. Calling the production backtest to compute expected scores could conceal the same bug on both sides. A solver record needs the right premises and claim as well as a matching status.

When changing scoring, add a case that a faulty evaluator would accept. Keep previously measured answers intact. Explain any expected score change in the PR and link the old results by commit.

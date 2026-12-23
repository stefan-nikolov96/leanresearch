# Research vocabulary

The [default skill](skills/leanresearch/SKILL.md) supports agent-directed research. The agent decides which claim to test, which [tools](docs/tools.md) to use and when to seek an independent challenge. A [project](GLOSSARY.md) can contain several investigations. Each investigation can include several claims, runs and experiments.

## Agent-directed research

| Term | Meaning in this project |
| --- | --- |
| Search | A public mathematical query prompted by a local observation and a decision. A new query can retrieve previously unseen declarations. An exact replay reuses the saved response. |
| Lead | A Lean declaration with its type, assumptions and retrieval source. Its relevance to a particular inference needs review. |
| Hypothesis | An explanation linked to an observation and a distinguishing prediction. |
| Claim | A proposition over an explicit domain. A counterexample must satisfy the premises and violate the conclusion. |
| Guarantee | A property established for the stated domain. For a solver result, the guarantee is limited to the encoding. |
| Evidence | The source, check or measurement behind a decision. The [journal](GLOSSARY.md#journal) keeps it with the run. |
| Dossier | A view of the journal for a run or a particular entry. A focused dossier includes follow-up work and the sources behind it. |
| Comparison | The inputs, sources and measurements of selected completed experiments, side by side. The researcher checks comparability and interprets the results. |
| Challenge | A review of a result and its supporting evidence. The host can give the question and relevant entries to a fresh reviewer, withholding earlier verdicts. |

## Reviewed workflow

The [reviewed workflow](docs/reviewed.md) adds explicit decisions, review rules and checkpoints. It keeps a pool of competing hypotheses, including alternatives set aside for later.

| Term | Meaning in a reviewed study |
| --- | --- |
| Opportunity | An unexplained contrast tied to a sourced observation and a possible test. It stays in the investigation until discovery promotes it or its evidence is withdrawn. |
| Shortlist | An ordered subset of untested hypotheses. The agent promotes the first to a proposal and reuses the rest until evidence changes the choice or the list empties. |
| Proposal | A candidate idea grounded in an observation, with a distinguishing prediction and a falsifier. A valid experiment can inform a [research handoff](GLOSSARY.md#research-handoff). Only a confirmed nominee yields a [solution proposal](GLOSSARY.md#solution-proposal). |
| Research dossier | The record for a single proposal, including its claim, checks, design, experiment reference, measurement, comments and decision history. An investigation owns the shared objective, observations, hypotheses and external constraints. |
| Challenger comment | A reviewer’s observation tied to one dossier and stage. Its level determines the next action. Qualifying a claim limits what the evidence supports while preserving the original decision rule. |
| Screen | A short, cited comparison of a hypothesis, design or result against its requirements. A concern can reopen the affected work. |
| Audit | A separate review of a consequential change, a sampled screen, an answer to a challenge, a handoff or a nomination. The auditor assesses the evidence in fresh context. |
| Assessment | The dossier records experiment validity, support for the prediction and eligibility for nomination separately. An eligible result must be valid and meet the original rule and every fixed numeric criterion. |

## Benchmark labels

A **trial** is one agent attempt under an assigned condition and budget. A replay executes its submitted program and adds no independent agent observation.

For [current comparisons](skills/benchmark-leanresearch/SKILL.md#compare-a-and-b), **A** is the frozen skill-only control. **B** is the autonomous skill with optional tools and on-demand references. Both have Python, Z3 and public Lean Finder access. The default skill uses B. A **lesson** is a curated, conditional observation about a win or mistake, tied to the source entry that motivated it.

**Historical labels.** Gauge and handoff studies used B for the reviewed workflow. B → A gave its research handoff to a fresh skill-only developer with the remaining budget. Keep those labels and their revisions with the original results. Stored journal identifiers stay unchanged. `"tools"` identifies direct runs and `"B"` identifies reviewed runs. Benchmark assignment comes from the trial manifest.

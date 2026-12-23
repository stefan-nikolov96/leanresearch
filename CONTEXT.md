# Research vocabulary

leanresearch helps an agent decide which mathematical claim to test and whether the resulting model is worth using. A [project](GLOSSARY.md) can contain several investigations. One investigation may include several claims, runs and experiments. The agent chooses the order.

| Term | Meaning in this project |
| --- | --- |
| Search | A public mathematical query prompted by a local observation and a decision. A new query can retrieve previously unseen declarations. An exact replay reuses the saved response. |
| Lead | A Lean declaration with its type, assumptions and retrieval source. Its relevance to a particular inference needs review. |
| Opportunity | An unexplained contrast tied to a sourced observation and a possible test. It stays in the investigation until discovery promotes it or its evidence is withdrawn. |
| Hypothesis | An explanation linked to an observation and a distinguishing prediction. The investigation keeps a pool of these, including alternatives set aside for later. |
| Shortlist | An ordered subset of untested hypotheses. The agent promotes the first to a proposal and reuses the rest until evidence changes the choice or the list empties. |
| Proposal | A candidate idea grounded in an observation, with a distinguishing prediction and a falsifier. A valid experiment can inform a [research handoff](GLOSSARY.md#research-handoff). Only a confirmed nominee yields a [solution proposal](GLOSSARY.md#solution-proposal). |
| Research dossier | The record for a single proposal, including its claim, checks, design, experiment reference, measurement, comments and decision history. An investigation owns the shared objective, observations, hypotheses and external constraints. |
| Challenger comment | A reviewer’s observation tied to one dossier and stage. Its level determines the next action. Qualifying a claim limits what the evidence supports while preserving the original decision rule. |
| Screen | A short, cited comparison of a hypothesis, design or result against its requirements. A concern can reopen the affected work. |
| Audit | A separate review of a consequential change, a sampled screen, an answer to a challenge, a handoff or a nomination. The auditor assesses the evidence in fresh context. |
| Assessment | The dossier records experiment validity, support for the prediction and eligibility for nomination separately. An eligible result must be valid and meet the original rule and every fixed numeric criterion. |
| Claim | A proposition over an explicit domain. A counterexample must satisfy the premises and violate the conclusion. |
| Guarantee | A property established for the stated domain. For a solver result, the guarantee is limited to the encoding. |
| Experiment | A comparison of rules and a baseline on matched observations. The choice is fixed on development data before inspecting holdout results. |
| Evidence | The source, check or measurement behind a decision. A journal groups these records by run. |
| Trial | One agent attempt under an assigned condition and budget. A replay executes its submitted program. It adds no independent agent observation. |

In [A/B comparisons](benchmarks/gauge/README.md), **A** is the agent with the research skill and access to Lean Finder. **B** is the same agent and skill with Discovery, Verification, Experiments and the reviewed dossier workflow. Use a fresh matched pair for every block. Keep historical labels tied to the commit that defined them.

**B → A** is one trial with a shared allowance. B investigates which directions merit development. A takes the [research handoff](docs/reviewed.md#hand-research-to-a-developer) in fresh context and owns refinement and final selection.

# Evidence for a research decision

Use the [research skill](../skills/leanresearch/SKILL.md) directly or with the [optional reviewed runner](reviewed.md). Fix the decision before ranking candidates. Record the baseline, eligible observations, primary metric, acceptance threshold, tie rule, constraints and budget. Keep the final evaluation data outside the search process.

## What belongs in the brief

Share observations, sources, limitations and open questions. Keep proposed causes and solutions in a separate record until discovery has produced an independent alternative. For example, “the last three baseline errors have the same sign” is checkable against a trace. “The sensor is drifting” is a hypothesis.

In each proposal’s research dossier, record what it predicts differently from a credible rival, what would falsify it and why its next test merits the cost. When probabilities are unknown, explain the priority in words. Update the brief with development measurements and failures. Keep the earlier evidence and mark any superseded assumption so another investigator can reconstruct why priorities changed.

| Evidence | What to keep | What it can establish |
| --- | --- | --- |
| Discovery | Initial hypothesis, original query, declaration, type, assumptions and use | Whether the lead changed a test, confirmed an existing idea or served only as a citation |
| Verification | Domain, quantifiers, check mode, premises, tested formula, solver result and witness if available | An outcome about the encoding. Validate witnesses in the original problem and explain any gap between the model and encoding. |
| Experiment | Data fingerprint, baseline, eligible count, metric, selection rule and independent evaluation | A comparison under the observed conditions. Report uncertainty or distribution shifts that could reverse it. |

## When to reopen work

Screen the hypothesis after formalization, the experiment before full execution and the evidence before selection. A short approval should point to a checkable result. For example, a comparison on identical forecast origins supports a matched design. A sensitivity proof alone cannot establish that match or a gain in forecast accuracy.

Use the [review levels](reviewed.md#review-levels) to separate uncertainty about a mechanism from an invalid experiment. If a pooled gain might conceal losses for some groups, request a cheap breakdown from existing predictions. Keep the agreed pooled metric. Record the qualification against this proposal and address it when choosing a winner. Discovery alone can turn a competing explanation into a queued proposal.

For a challenge or demonstrated violation, give the strongest objection, its effect on the decision and the cheapest test that could settle it. Route the feedback to the source of the problem.

| Finding | Next action |
| --- | --- |
| Two mechanisms make the same prediction in every available case | Return to discovery for a distinguishing observation or defer both claims. |
| The proof omits an allowed input | Correct the domain and repeat the affected verification. |
| A transformation uses future outcomes | Repair the experiment and regenerate affected predictions. |
| The scorer averages series instead of pooling eligible observations | Recompute the metric from saved predictions if they remain valid. |
| Bias falls but the agreed absolute error increases | Record a valid negative result. Keep the original acceptance rule. |

Use `INCONCLUSIVE` for a specific unresolved uncertainty. Set a small pilot budget and name the outcome that would change the verdict before running it. Defer if the pilot cannot settle the issue. For sampled audits, give an independent reviewer the same evidence without the initial verdict. Retain both judgments, disagreements and review costs.

## Close the investigation

Freeze one eligible nomination or retain the incumbent. Evaluate the frozen choice once on independent data. A change to the metric or model after seeing results starts a new question. Treat previously inspected results as exploratory and use fresh data for confirmation.

Keep journals and scratch data in `.leanresearch/`. If a finding needs follow-up, search GitHub Issues and add the smallest reproducible example, relevant commit and next test to the appropriate thread. Review exported evidence for private data first.

For a workflow comparison, use the [benchmark skill](../skills/benchmark-leanresearch/SKILL.md). Repeated choices of the same model on the same data yield one forecast comparison.

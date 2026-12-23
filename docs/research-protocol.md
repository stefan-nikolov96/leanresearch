# Evidence for a research decision

For autonomous research use the [default skill](../skills/leanresearch/SKILL.md) and its [experimental design guide](../skills/leanresearch/references/experimental-design.md). The screens, dossiers, handoff and historical B label below belong to the [optional reviewed runner](reviewed.md).

Record the objective, constraints and budget. [Open questions](reviewed.md#start-from-a-prompt) can end with a shortlist. For empirical comparisons, fix the baseline, eligible observations, primary metric, acceptance threshold and tie rule before ranking candidates. Keep the final evaluation data outside the search process.

## What belongs in the brief

Share observations, sources, limitations and open questions. Keep proposed causes and solutions in a separate record until discovery has produced an independent alternative. For example, “the last three baseline errors have the same sign” is checkable against a trace. “The sensor is drifting” is a hypothesis.

Use the [hypothesis pool](reviewed.md#hypothesis-pool-and-shortlist) to retain competing explanations cheaply. Record the observation, mechanism and distinguishing prediction for each. Search as often as useful. Shortlist a few at the point of choosing a test. Keep their order unless new information changes the choice or the list empties. Explain any change and reconsider parked ideas when their assumptions change.

In each proposal’s research dossier, record what it predicts differently from a credible rival, what would falsify it and why its next test merits the cost. When probabilities are unknown, explain the priority in words. Update the brief with development measurements and failures. Keep the earlier evidence and mark any superseded assumption so another investigator can reconstruct why priorities changed.

| Evidence | What to keep | What it can establish |
| --- | --- | --- |
| Discovery | Initial hypothesis, original query, declaration, type, assumptions and use | Whether the lead changed a test, confirmed an existing idea or served only as a citation |
| Verification | Domain, quantifiers, check mode, premises, tested formula, solver result and witness if available | An outcome about the encoding. Validate witnesses in the original problem and explain any gap between the model and encoding. |
| Experiment | Data fingerprint, baseline, eligible count, metric, decision rule and any independent evaluation | A comparison under the observed conditions. Report uncertainty or distribution shifts that could reverse it. |

Preserve a surprising contrast as an [opportunity](reviewed.md#opportunities).
Link its source and name a test that could separate explanations. Before
refining a candidate or stopping, compare that action with the strongest
open opportunity. A reviewer can identify a contrast without committing
the investigation to a new experiment.

## From observation to new experiment

Search while a decision is open. Suppose calibration values are known at a few points and a model oscillates sharply between them. The obvious next step might be to tune the degree of the fitted polynomial. Ask instead whether interpolation can preserve a given sensitivity bound.

1. Ask Lean Finder for a real-valued Lipschitz extension from a subset of a metric space. Use the [search commands](../README.md#find-mathematical-results) or the benchmark's shared search channel.
2. Inspect `LipschitzOnWith.extend_real` if returned. It requires the observed values to satisfy the bound on the subset. Check every pair of calibration points. A violating pair rules out an exact extension at that bound. The observations might still admit an approximate fit.
3. If the premise holds, compare a bounded extension against the polynomial on the same development points. Verify the proposed implementation separately. An existence theorem supplies neither a fitted implementation nor a guarantee of prediction accuracy.
4. Record which proposal, check or priority changed. A useful negative answer could replace an expensive fit with a pairwise feasibility check. A familiar identity cited after the choice can be marked `citation_only`.

Keep the scientific motivation local. Send only the public mathematical relation. Log failures and empty results, then reformulate if an unresolved distinction still matters. For an empirical question with no material mathematical lead, explain the direct test and proceed. Search volume earns no credit.

## When to reopen work

Screen the hypothesis after formalization, the experiment before full execution and the evidence before selection. Cite both sides and say what you checked. For example, a comparison on identical forecast origins supports a matched design. A sensitivity proof alone cannot establish that match or a gain in forecast accuracy.

Record [three judgments](reviewed.md#reading-an-assessment) separately. Was the experiment valid? Did it support the prediction? Did the result qualify for nomination? A loss in one group refutes a prediction of universal improvement even when the pooled score improves. Narrow the claim. If the original rule required gains in every group, the candidate is ineligible.

Use the [review levels](reviewed.md#review-levels) to separate uncertainty about a mechanism from an invalid experiment. If a pooled gain might conceal losses for some groups, identify the groups in question and state how gains or losses in them would change the claim. Compute that contrast on saved predictions. Explain its effect at the next decision. Keep the agreed pooled metric. Record the qualification against this proposal and address it when choosing a winner. Discovery adds competing explanations to the pool. Prioritization promotes one to a proposal.

For a challenge or demonstrated violation, give the strongest objection, its effect on the decision and the cheapest test that could settle it. Route the feedback to the source of the problem.

| Finding | Next action |
| --- | --- |
| Two mechanisms make the same prediction in every available case | Return to discovery for a distinguishing observation or defer both claims. |
| The proof omits an allowed input | Correct the domain and repeat the affected verification. |
| A transformation uses future outcomes | Repair the experiment and regenerate affected predictions. |
| The scorer averages series instead of pooling eligible observations | Recompute the metric from saved predictions if they remain valid. |
| Bias falls but the agreed absolute error increases | Record a valid negative result. Keep the original acceptance rule. |

Use `INCONCLUSIVE` for a specific unresolved uncertainty. Set a small pilot budget and name the outcome that would change the verdict before running it. Defer if the pilot cannot settle the issue.

Give an [independent auditor](reviewed.md#independent-audits) fresh context for consequential changes, a sample of routine advances and answers to challenges. Withhold the current screen's verdict. Retain both judgments, disagreements and review costs.

## Decide what merits development

In B, run the smallest experiment that can change the ranking of mechanisms. Record which parts changed together. A loss after changing two components leaves their individual effects open. For example, if a new forecast and a new decision rule lose together, test the rule with the original forecast before dismissing the rule.

Once further work mainly concerns implementation or tuning, send the [ranked research directions](reviewed.md#hand-research-to-a-developer) to an independent auditor. Include a losing prototype only when a specific test could change the decision. Retain the incumbent when nothing warrants development.

For B → A, count research and refinement against one allowance. A reviews the code and reproduces the relevant development measurements before iterating. A owns the final implementation choice. Keep the independent evaluation sealed throughout both stages.

## Close the investigation

For a standalone nomination, have the auditor compare the strongest completed alternative, identify counterevidence and state the surviving claim. Freeze one approved nomination or retain the incumbent. For B → A, freeze A’s choice. Evaluate the frozen choice once on independent data. A change to the metric or model after seeing results starts a new question. Treat previously inspected results as exploratory and use fresh data for confirmation.

Keep managed journals and results under the [configured data root](projects.md#choose-a-data-root). If a finding needs follow-up, search GitHub Issues and add the smallest reproducible example, relevant commit and next test to the appropriate thread. Review exported evidence for private data first.

For a workflow comparison, use the [benchmark skill](../skills/benchmark-leanresearch/SKILL.md). Repeated choices of the same model on the same data yield one forecast comparison.

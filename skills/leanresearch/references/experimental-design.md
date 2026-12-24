# Spend the next experiment on a decision

What would make you prefer the strongest rival? If nothing observable would, explain the uncertainty or the reason to stop. If two explanations predict the same result, find an input on which they disagree.

**Metric.** A score capped at 25 can certify reaching a target of 25. It cannot rank two policies that both hit the cap. If the goal is endurance, measure beyond the ceiling with the same seeds and horizon, and show how many trials still hit the new limit. Keep the agreed primary evaluation fixed. Ask about purpose if reaching the threshold and maximizing endurance would favor different answers.

**Attribution.** A new predictor and decision rule together beat the incumbent. Keep the old predictor and run the new rule. Also try the new predictor with the old rule when affordable. If only their combination helps, investigate an interaction. When a stronger theoretical guarantee loses to a simpler baseline, check the implemented assumptions before discarding the family.

**Support.** Suppose four independent events contribute changes of +12, −2, −2 and −2. The total is +6, but removing the first event reverses the ranking. Check paired differences and count independent events behind a gain. Thousands of readings from the same few episodes can exaggerate confidence. Preserve rare events when they drive the user's objective and report the sensitivity.

[Compare saved experiments](../../../docs/tools.md#analyze-saved-experiments) with `study.compare(ids, analyze=True, directions={"mae": "min"})`. Put the baseline first. Inspect warnings, tradeoffs and changes where a single parameter differs. For a mean, save observations keyed by case ID to see which removals reverse a ranking. Use meaningful independent units such as storms or days.

Match the available information, eligible observations and resource budget. Separate exploratory comparisons from a frozen choice tested on untouched data. A replay checks reproducibility. Use a fresh reviewer for doubts that could change a consequential decision. Share the question, evidence and assumptions without your verdict.

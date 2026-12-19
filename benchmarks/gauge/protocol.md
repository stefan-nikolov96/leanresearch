# Gauge pilot protocol

The question is whether adding a skill and then a reusable tool package changes the correctness of a small research result. A secondary question is how much observable execution work each approach requires. This pilot has one task. It cannot establish general superiority or a speedup.

Run five fresh agents per condition. Rotate launch order in blocks of three. Each gets the same model family and default effort, a fresh context and working directory, the task, Python, Z3, identical development traces and the six archived Lean Finder searches. Arm A uses these directly. Arm B also reads the research skill. Arm C gets the same skill and uses the Python tools with their guide and journal. The raw hits are held fixed to isolate workflow effects and keep the task offline. This does not measure live retrieval quality.

Give each agent at most six Python invocations, including submission. Each invocation has a 15 second subprocess timeout. The wrapper records executed code, output, errors and duration. Log the number of attempts, failures, and submitted script bytes. Elapsed time from first invocation through submission excludes initial deliberation. It includes gaps between invocations. These are command observations, not private reasoning, token counts, or API billing. No missing telemetry should be estimated. A timeout counts as a failed command. No grading feedback, revisions after submission, or removal of weak runs.

A complete submission must meet all of these conditions.

1. Select an existing declaration and explain its relevance. Check its actual signature.
2. Resolve the proposed rule and supply an independently checkable counterexample if it fails.
3. Choose a safe grid point and give its exact worst change to within 1e-6. Justify the bound for all real errors and attainability.
4. Use the specified development optimum, eligible count and two MAEs within 1e-6.
5. Give a meaningful limitation and replay the submitted solution from the original inputs.

The automatic scorer checks names, numerical evidence, grid membership, the guarantee and the empirical selection. Review reasoning, use of data and scope separately. A syntactically valid answer with an incorrect result is a failure. A reference evaluator uses integer arithmetic on hundredths and all corners of the error cube, independent of the toolkit. Only unlock hidden results after all submissions close. Score each valid safe choice against persistence using all eligible holdout forecasts. Repeats selecting the same rule share one test result.

Data are synthetic. Precommit the holdout using its SHA-256 digest. The generator and the evaluation split stay outside the participant directories. Once published this is a replay fixture, not a fresh blind evaluation.

# Can the reviewer distinguish a weak proposal from a risky one?

This offline exercise isolates screening from proposal generation and experiment outcomes. The 12 synthetic cases include four each for hypotheses, experimental designs and evidence. A reviewer gets one pass over the packets, no lookup, no argumentation and no feedback. A pass at the hypothesis stage means an experiment is worth pursuing. The empirical prediction may still be wrong.

## Run a practice review

From the checkout root, choose a fresh directory for each reviewer.

```sh
mkdir -p .leanresearch
run=$(mktemp -d .leanresearch/screening.XXXXXXXX)
echo "$run"
.venv/bin/python -m benchmarks.screening queue > "$run/queue.json"
```

Give a fresh reviewer only `queue.json` in a separate workspace. It includes the instructions and the JSON response format. Save the single response as `$run/answers.json`. Close every assignment before grading. Preserve malformed and missing responses as failed assignments. Record the commit, model settings, elapsed time and token usage if available.

```sh
.venv/bin/python -m benchmarks.screening grade "$run/answers.json"
```

The grader rejects incomplete responses, duplicate keys, unknown evidence IDs and malformed verdicts. The [key](key.json) stays outside the queue. Anyone with checkout access can read it. These public cases are practice material. Use fresh withheld cases to compare review policies.

## Read the results

The confusion matrix has expected verdicts as rows and submitted verdicts as columns. Compare each cell with its row total. A reviewer who passes everything incurs five false approvals of defective proposals and three premature approvals of unresolved cases. A reviewer who challenges everything raises four false objections to defensible steps.

- `argumentation_rate` and `pilot_rate` give the fractions routed to CHALLENGE and INCONCLUSIVE. Measure actual review cost separately.
- `misses` identifies misrouted cases and correct passes lacking the decisive references. A missing reference leaves the submitted verdict in the matrix.
- Inspect concerns against the keyed reasons after grading. The grader checks structure and cited IDs only. An irrelevant objection can still receive the expected routing label.

Keep the reviewer's errors separate from later repair success, research outcomes and runtime. Repeated grading of the same answers gives no additional independent evidence.

# What did the search change?

[Explore the call budget and noise comparison](report.html) · [Trial results](summary.csv) · [Per-call findings](progress.json) · [Protocol](protocol.md)

**All six agents proposed the same mathematical test before consulting the saved Lean Finder results.** Each found a relevant declaration. Each used it to confirm the proposed upper bound. No agent credited the search with changing a test or decision. This task measures the ability to find support for a known idea. It gives little information about discovering an unfamiliar idea.

This is one calibration block on 19 December 2026. Each condition ran once in a fresh Codex agent context, with inherited model settings and default effort. Runs overlapped in the order shown. All participants had Python 3.11.5, Z3 4.16.0, the same six development traces, and the same 30 saved results. I checked the submitted code for actual use of each assigned tool. All four tool conditions used the assigned modules. No online searches or Lean kernel checks were performed.

| Condition | Added to base | First valid counterexample | First valid scored pair | Submission |
| --- | --- | ---: | ---: | ---: |
| A | Nothing | 1 | 3 | 3 |
| B | Skill | 1 | 3 | 4 |
| C1 | Skill and Discovery | 1 | 2 | 2 |
| C2 | Skill and Verification | 1 | 3 | 3 |
| C3 | Skill and Experiments | 1 | 2 | 3 |
| C | Skill and all three | 1 | 2 | 3 |

Numbers are Python call indices. Each run also included reading the brief and recording a proposal. All 18 Python calls executed successfully. Each condition reported exactly one distinct validated parameter pair. A reported candidate is credited only if the evaluator verifies its safety, exact worst change, sample count, MAE and baseline. The table shows when evidence first appeared in output. The underlying idea may have occurred earlier. One observation per condition cannot support a ranking. Full model build, tokens and billing were unavailable, so those costs remain unmeasured.

## A correct proof can coexist with a worse forecast

Every agent refuted the false shortcut, accepted the true nonnegative subfamily and correctly withheld judgment on the specific unseen sample. Everyone initially expected the false shortcut to fail. There were **zero opportunities** to measure correction of a mistaken initial belief.

Each selected (2, 2). Its worst change is 1.4 for any admissible error vector. This is a sensitivity guarantee. Noise can still make another predictor more accurate.

| Synthetic sample | Forecasts | Persistence MAE | Fixed rule MAE | Error reduction |
| --- | ---: | ---: | ---: | ---: |
| New holdout | 495 | 0.87980 | 0.77831 | 11.54% |
| Stress sample before added noise, follow-up | 495 | 0.86271 | 0.75657 | 12.30% |
| Same stress sample with added noise | 495 | 1.63119 | 1.73111 | −6.13% |

The holdout and noisy sample were fixed before staging. I added the middle row after seeing the reversal, using the original readings from seed 817644. It isolates the perturbation on those particular traces. Error reduction is one minus the ratio of pooled MAEs. The six agents chose a single forecast, giving one comparison per sample.

The six new programs and the 15 [original programs](../gauge/results) all reproduced their complete original JSON. All 21 selected (−3, 2) on changed development data and (−6, −6) under an exact tie. Those replay diagnostics check recomputation and tie handling. Only the original explanations received a prose review. The [retrospective audit](pilot_audit.csv) uses the **new** evaluation splits. It leaves the pilot's published holdout result and timings intact. The original C1 through C5 were repetitions of the full toolkit condition.

## Why these results are harder to fake

- **Discovery** binds a citation to its query, version, original rank and signature. A label-free [review](reviews.json) compares the initial proposal with the cited inference. I reviewed those packets in digest order. I was also the evaluator. Solver mentions can give hints about treatment. This is a single review, with no claim of independent reviewer agreement.
- **Verification** checks coefficients, a maximizing error vector and a strict counterexample against an independent oracle. The [pilot journal audit](../gauge/evidence.py) tests the error domain and the negated assertion separately with Z3. Checking only the joint solver status would let an unrelated true statement pass. The original ten solver records passed, including their refuting witnesses.
- **Experiments** checks all 60 candidate labels and all six series per candidate in each new answer. The audit also checked the five original tool journals, including 300 labeled pooled scores and 1,800 individual series errors.
- **Review and replay** remain separate. Existing reviews become invalid when a statement, proposal or answer changes. A missing review leaves the submission pending. A passing machine check alone cannot certify prose. See the [regression cases](../../tests/test_gauge_calibration.py).

## Reproduce

From the repository root with the package installed, run the following. The first two commands only inspect stored results and check the recorded formulas. The last two execute trusted local Python submissions in new temporary folders. Review code before execution. Directory staging provides no OS sandbox.

```sh
python -m benchmarks.gauge_calibration.evaluate
python -m benchmarks.gauge_calibration.evaluate --pilot
python -m benchmarks.gauge_calibration.evaluate --replay --csv /tmp/gauge-calibration.csv --curves /tmp/gauge-progress.json
python -m benchmarks.gauge_calibration.evaluate --pilot --replay --csv /tmp/gauge-pilot-audit.csv
```

A stored result without a fresh replay prints `pending_replay`. The validation status covers the original submission. Inspect `shift` and `ties` separately. Empty fields denote missing or inapplicable observations. No total score combines these measures.

## Stage a practice block

Use fresh paths. Give each independent participant only its directory and ask it to read `brief.md`. Wait for every assigned participant to finish or exhaust the budget. The collector keeps assigned trials even if they have no submission.

```sh
python -m benchmarks.gauge_calibration.prepare /tmp/gauge-practice --blocks 1
# After participants finish
python -m benchmarks.gauge_calibration.collect /tmp/gauge-practice /tmp/gauge-records /tmp/gauge-queue.json
```

Give the reviewer the task, [rubric](protocol.md) and queue. Store a JSON dictionary keyed by each full packet digest. Each value has boolean fields `relevance`, `proof`, `limitation` and `impact`, plus a short `note`. True for impact means the disclosure is supported, including honest confirmation or citation only. Keep the review file separate from the participant directories.

```sh
python -m benchmarks.gauge_calibration.evaluate --results /tmp/gauge-records --reviews /tmp/gauge-reviews.json --replay
```

These public fixtures are for calibration and regression. To test whether discovery changes decisions, use an unseen task with two plausible competing mathematical checks, one of which fails an assumption. Keep the same evidence budget and require a decision before and after the search.

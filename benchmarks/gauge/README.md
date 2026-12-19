# What did the skill and tools add?

**One bounded forecasting problem · 15 fresh agent contexts · 19 December 2026**

[Explore the coefficient pairs and individual trials in the offline report](report.html).

All three conditions solved the task in every trial. The runs show a concrete benefit in the records we can inspect. They give no evidence of improved accuracy or fewer commands on this task. The base agent already scored the maximum.

| Condition | Passed and replayed | Python calls | Failed calls, total | Measured interval | Python runtime |
| --- | ---: | ---: | ---: | ---: | ---: |
| A · Base | 5/5 | 3 (2–4) | 0 | 20.6 s (12.1–21.3) | 0.53 s (0.38–0.81) |
| B · Base and skill | 5/5 | 3 (3–3) | 0 | 22.3 s (21.1–24.2) | 0.47 s (0.42–0.90) |
| C · Base, skill and tools | 5/5 | 3 (2–4) | 1 | 26.2 s (24.0–30.0) | 1.10 s (0.80–1.81) |

Call and timing columns report medians with ranges across five trials. C3's attempted counterexample changed the forecast by exactly 1.4 and failed its assertion. The next invocation corrected a sign and reached 1.8. No trial dropped out. [Per-trial results](summary.csv) · [Protocol](protocol.md) · [Original task](task.md).

## What the agents found

Each agent searched the same 30 ranked hits from six public Lean Finder queries. Ten cited `Finset.abs_sum_le_sum_abs`, three cited `AbsoluteValue.add_le` and two cited `abs_mul`. These support different steps of the same argument. I reviewed all 15 explanations against the saved signatures. Each identified the correct operation, justified the continuous bound and named a generalization risk.

The forecast uses the three most recent readings, newest first. Collecting coefficients gives the exact maximum change under independent input errors of magnitude at most one.

```text
forecast     = x0 + p(x0 − x1)/10 + q(x1 − x2)/10
worst change = (|10 + p| + |q − p| + |q|) / 10
```

The triangle inequality gives an upper bound. Choosing each error to match the sign of its coefficient attains the bound. The lowest development error without the bound was 0.87105 at (4, 3), which can amplify the error to 1.8. The proposed shortcut of allowing both parameters between −2 and 2 fails. For (2, −2), errors (+1, −1, +1) change the forecast by 1.8. The limit is 1.4. The independent evaluator checks all eight corners for each of the 169 pairs. It finds 60 admissible choices.

Every submission selected (2, 2), which has worst change 1.4. This yields the simple rule `1.2 x0 − 0.2 x2`. The middle reading cancels.

| Synthetic data | Traces | Forecasts | Persistence MAE | Selected MAE |
| --- | ---: | ---: | ---: | ---: |
| Development | 6 | 246 | 1.09642 | 0.92852 |
| Held out | 12 | 495 | 0.88630 | 0.78255 |

The selected rule lowered holdout mean absolute error by **11.71%** compared with persistence. There was one unique forecast to evaluate. The fifteen repetitions do not give fifteen independent estimates of forecast performance.

## What was measured

We used fresh Codex subagents with the same inherited model settings and default effort. Launch order rotated through ABC, BCA, CAB, ABC and BCA. Runs overlapped. Each received the same Python 3.11.5 environment, Z3 4.16.0, data, library, task and six Python invocations of up to 15 seconds each. The model service did not expose a pinned build identifier or per-agent token billing. B and C read the same [skill](../../skills/leanresearch/SKILL.md). C also received the [tool guide](tools.md) and was asked to retain evidence. The starting prompt and task describe the working-directory boundary. The directories were separated by instructions and file staging, without OS-level isolation.

The measured interval starts at the first Python call and ends at the submission. It includes gaps between calls and excludes initial reading and planning. Python runtime sums subprocess durations, including launch. Neither metric measures full agent latency. Scheduling, prompt length, extra work and small sample size limit timing comparisons. We cannot conclude a general speed difference or infer token cost. The archived search responses remove network variance and do not test how well an agent independently discovers useful queries.

All arms wrote rerunnable programs and an algebraic justification. C additionally produced five structured evidence journals, including ten Z3 checks and five sets of 60 candidate scores. All replayed solver decisions matched. Each score distribution agreed with the independent evaluator. Recording was specifically requested in C, so evidence volume is a deliverable rather than a competitive win. Every C program also implemented its own exact arithmetic. The package now offers exact scoring, added after the pilot. Original timings, programs and answers are preserved.

**Decision.** Keep a simple agent as the control. Use the toolkit when checks and comparisons need to be inspected or repeated. To separate the skill from the tool effect in a harder trial, give every arm identical evidence obligations and a fresh problem with several defensible model families.

## Reproduce the comparison

Run from the repository root after installing the package.

```sh
python -m benchmarks.gauge.evaluate
python -m benchmarks.gauge.evaluate --replay --csv /tmp/gauge-replay.csv
```

The first command scores the stored answers, checks the precommitted [holdout digest](holdout.sha256) and re-solves C's saved SMT-LIB formulas. The second explicitly executes each archived [submission](results) in a fresh temporary directory. Review programs before running them. The runner is for trusted code. Replaying a script verifies its output without resampling the agent or replacing original timings.

The [generator](generate.py) creates independent traces from noisy integrated velocities with varying persistence and measurement noise. Agents saw only development observations. Holdout results were opened after all submissions. Both splits are now public.

To stage another practice run, use `python -m benchmarks.gauge.prepare /tmp/new-gauge` with a fresh destination. Give each independent participant its own working directory and ask it to read `brief.md`. After the runs close, use `python -m benchmarks.gauge.evaluate --collect /tmp/new-gauge --results /tmp/new-scores`. Use new data and a new question for a genuine blind comparison.

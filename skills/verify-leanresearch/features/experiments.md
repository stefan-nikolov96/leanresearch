# Experiments

Compare a forecasting rule to persistence on identical observations.

## Sub-features

- Per-series errors, pooling, tie order, exact selection and holdout comparison.

## How to get to it (user POV)

Use `leanresearch.experiments.backtest` in Python or run the gauge example through the harness.

## Driving it with make verify

Preconditions include the development data and the holdout matching its committed digest.

- Run `make verify`. Inspect `gauge.json` and `evidence.json`. Development has 60 candidates and 246 origins. The selection record locks (2, 2) before the 495-origin holdout comparison.
- Run `make test TESTS=tests.test_experiments` to check window order, exact values and failed predictions.

## Gotchas

The pooled MAE weights individual observations. Series lengths differ. Holdout results belong to the selected rule and cannot guide a second selection.

# Discovery

Locate a declaration and trace it back to its saved search.

## Sub-features

- Exact request replay, local term matching and offline cache misses.

## How to get to it (user POV)

Use `.venv/bin/leanresearch search` or `.venv/bin/leanresearch match` with `--cache benchmarks/gauge/library`. Python callers use `search` and `match`.

## Driving it with make verify

Preconditions include the six saved searches.

- Run `make verify`. In `search.json`, the triangle inequality query returns `AbsoluteValue.add_le` first. In `match.json`, look for `Finset.abs_sum_le_sum_abs` and its source query.
- Check `miss.json` for exit 2 and a cache miss. The harness also checks the empty cache was untouched.
- Run `make test TESTS=tests.test_discovery` for malformed results and the mocked network boundary.

## Gotchas

The original rank can differ from local match order. Keep live requests opt-in and separate from the frozen library.

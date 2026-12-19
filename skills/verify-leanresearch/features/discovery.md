# Discovery

Locate a declaration and trace it back to its saved search.

## Sub-features

- Semantic search on a miss, exact request replay, local term matching, response validation and trial logs.

## How to get to it (user POV)

Use `.venv/bin/leanresearch search --offline` or `.venv/bin/leanresearch match` with `--cache benchmarks/gauge/library`. Python callers use `search` and `match`.

## Driving it with make verify

Preconditions include the six saved searches.

- Run `make verify`. In `search.json`, the triangle inequality query returns `AbsoluteValue.add_le` first. In `match.json`, look for `Finset.abs_sum_le_sum_abs` and its source query.
- Check `miss.json` for exit 2 and a cache miss. The harness also checks the empty cache was untouched.
- Run `make test TESTS=tests.test_discovery` for malformed results and the mocked network boundary.

## Verify a live request separately

When network access is allowed, use an empty directory in `.leanresearch/` and a public question. The first call can reach Lean Finder. The second must replay the original response including timestamp, type and rank.

```sh
mkdir -p .leanresearch
cache=$(mktemp -d .leanresearch/lookup.XXXXXX)
query="A real-valued Lipschitz function on a subset of a metric space extends to the whole space with the same Lipschitz constant."
.venv/bin/leanresearch search "$query" --cache "$cache" > "$cache/first.out"
.venv/bin/leanresearch search "$query" --cache "$cache" --offline > "$cache/replay.out"
cmp "$cache/first.out" "$cache/replay.out"
```

Inspect the first response for relevant declarations. Empty hits and service errors are distinct outcomes. Never send private context. Preserve the artifacts, including the original citation rank, which can differ from local match order. Respect `LEANRESEARCH_OFFLINE=1` in a restricted environment.

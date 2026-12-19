# Verification

Check a proposed bound and obtain evidence for a failing case.

## Sub-features

- Consistency, universal claims, feasibility, witnesses and solver replay.

## How to get to it (user POV)

Use `leanresearch.verification.check` and `replay` in Python. The gauge example exercises a refutation and a proof.

## Driving it with make verify

Preconditions include working Z3 bindings.

- Run `make verify`. In `evidence.json`, the first verification refutes the proposed shortcut and supplies a witness. The second proves the selected rule's bound. The harness replays both.
- Run `make test TESTS=tests.test_verification` to cover inconsistent premises, undecided outcomes and feasibility.

## Gotchas

A satisfying model can vary between solver runs. Compare outcomes and substitute the witness into the original claim. An SMT check alone cannot certify a Lean proof.

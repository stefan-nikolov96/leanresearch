# Contributing to leanresearch

## Find the work

Search [issues](https://github.com/stefan-nikolov96/leanresearch/issues) and [pull requests](https://github.com/stefan-nikolov96/leanresearch/pulls) across open and closed work. For example, from a clone with the GitHub CLI installed, run `gh issue list --state all --search "forecast"` and `gh pr list --state all --search "forecast"`.

Use the [bug or proposal form](https://github.com/stefan-nikolov96/leanresearch/issues/new/choose) for a reproducible defect, a proposed change, or a research question with a testable outcome. Reuse an existing discussion when possible. A small self-contained correction can go straight to a PR. Keep private inputs, tokens and local paths out of public reports.

## Work from a checkout

Use a full Git clone, Python 3.10 or later, and Make on a POSIX system. Choose a short branch name describing the change, such as `123-check-forecast-ties`. Start from current `main` and preserve unrelated edits.

```sh
make setup
make doctor
make check
```

Setup installs the package into `.venv`. Use `make setup PYTHON=python3.12` to choose an interpreter on first setup. The checks run offline. For focused work use `make test TESTS=tests.test_experiments` or `make verify`. The [benchmark skill](skills/benchmark-leanresearch/SKILL.md) explains when to run trusted replays. Use `make help` for the other targets.

## Submit a focused change

1. Check the diff, stage only relevant files and run `git diff --cached --check`. Commit a coherent change with a descriptive message. Update the current documentation where behavior changed.
2. Push the topic branch with `git push -u origin HEAD` and open a PR against `main`. Fork contributors can use their fork as the push remote. Use `Closes #123` for an issue fully resolved on merge, or `Refs #123` for partial work.
3. Include the observed behavior, test commands, results, limitations and any migration steps. For a research change include the baseline, budget, outcome and evidence that would reverse the decision. Check CI with `gh pr checks`. Resolve failures on the same branch.
4. Keep decisions and review discussion on the issue and PR. Link follow-up work. Summarize lasting constraints beside the affected code or in the [module map](docs/architecture.md).

## History and releases

Use `git log --follow -- path` to trace a file and `git show COMMIT:path` to recover an earlier implementation. Give experiments descriptive names based on what they measure. Store repeat runs in ignored local output or attach reviewed artifacts to the relevant GitHub thread. A reviewed regression fixture belongs beside the test that consumes it.

The build derives the Python package version from Git through `setuptools-scm`. Reinstall after switching commits if the build metadata matters. For an authorized release, tag the tested commit, build from the clean tag and publish notes through GitHub Releases. Leave release numbers out of source files. Third-party version constraints, Mathlib snapshot versions and solver metadata describe dependencies and evidence.

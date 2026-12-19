# leanresearch

**Turn a hypothesis into an experiment you can rerun.**

A [research skill](skills/leanresearch/SKILL.md) and three Python tools for investigating mathematical models. The agent chooses what to try next. Each tool works on its own.

| Tool | What it does | Evidence to keep |
| --- | --- | --- |
| [Discovery](src/leanresearch/discovery.py) | Query Lean Finder or search archived declarations locally | Exact query, Mathlib version, retrieval time, ranks, statements and links |
| [Verification](src/leanresearch/verification.py) | Test logical consequences and feasibility with Z3 | Premises, test formula, outcome and exact variable assignments when available |
| [Experiments](src/leanresearch/experiments.py) | Compare forecasting rules on matched historical windows | Data fingerprint, forecast counts, baseline and per-series errors |

[The gauge pilot](benchmarks/gauge/README.md) compares a base agent, the same agent with the skill, and the same agent with the skill and tools. All 15 submissions passed. The tool-assisted runs also left replayable solver records. This one task leaves open whether the extra work improves research outcomes.

[Gauge calibration](benchmarks/gauge_calibration/README.md) separates Discovery, Verification and Experiments across six conditions with identical evidence requirements. All six agents proposed the key check before lookup. Their common forecast beat persistence on fresh traces and lost under added noise. [Explore the evidence by call budget](benchmarks/gauge_calibration/report.html).

## Contribute

Start with [AGENTS.md](AGENTS.md) for agent tasks or [CONTRIBUTING.md](CONTRIBUTING.md) for the GitHub workflow. From a clone, run `make setup` and `make check` to exercise the installed CLI, tests and benchmark grading. Use [GitHub Issues](https://github.com/stefan-nikolov96/leanresearch/issues) for bugs, proposals and research questions.

## Run locally

Use Python 3.10 or later. These commands start in the repository root. After installation, the examples and tests run offline.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python examples/gauge.py
python -m unittest -q
python -m benchmarks.gauge.evaluate
python -m benchmarks.gauge_calibration.evaluate
```

[The gauge example](examples/gauge.py) retrieves a mathematical lead, refutes a proposed guarantee, compares 60 admissible forecasts, checks the winner, then opens the holdout. It prints a run identifier. Use it to export the local evidence journal as JSON.

```sh
leanresearch evidence .leanresearch/gauge.db RUN_ID
```

For a smaller example using only the standard library, run `python3 examples/momentum.py`. It enumerates 512 paths to establish when repeating a previous move beats predicting no change.

## Find mathematical results

```sh
leanresearch match "absolute value sum" --cache benchmarks/gauge/library
leanresearch search "Triangle inequality for the absolute value of a sum of two real numbers." --cache benchmarks/gauge/library
```

`match` ranks local hits by term overlap, taking their original rank into account. `search` replays an exact request keyed by query, version and result count. To make a fresh semantic search, explicitly enable network access. The default cache is `.leanresearch/library`. Use a separate directory for each frozen experiment.

```sh
leanresearch search "When is the absolute value of a real number zero?" --online
```

A cache miss with `--online` sends the query to the public [Lean Finder](https://github.com/delta-lab-ai/lean-finder) proxy. Add `--refresh` to replace an existing response. Keep sensitive data out of queries. The pilot stores six responses for version v4.28.0 in [library](benchmarks/gauge/library). A retrieved declaration is a lead. Check its assumptions before applying it.

## Test a precise claim

```python
import z3
from leanresearch.verification import check, replay

x = z3.Real("x")
box = [x >= 0, x <= 1]
result = check(box, x < 1)
print(result.status, result.witness)   # refuted at x = 1
assert replay(result) == "refuted"
assert check(box, 3*x == 1, mode="exists").status == "feasible"
```

The default searches for a violation and returns `proved` or `refuted`. Existence queries return `feasible` or `infeasible`. Contradictory premises return `inconsistent` in both modes. A solver timeout or other undecided result stays `unknown`. Use free real or integer constants for unknowns and exact SMT arithmetic near boundaries. The witness lists free constants in SMT syntax. The saved formulas let you repeat the decision with Z3. The guarantee applies to the encoding. No Lean proof is compiled.

## Compare experiments

```python
from leanresearch.experiments import backtest

run = backtest(
    {"gauge": [1, 2, 4, 5, 6]},
    {"persistence": lambda w: w[-1], "momentum": lambda w: 2*w[-1] - w[-2]},
    history=2, horizon=1, exact=True,
)
print(run.best(), run.scores["momentum"].mae)
```

A rule receives a fixed tuple from oldest to newest. Each origin stays within one series. Failed predictions stop the comparison. Mean absolute error pools all eligible observations. Use `run.best("worst_series_mae")` for the worst series or `tie_key` to specify tie order. Use pure functions and keep fitted parameters and model selection separate from future observations. The API cannot prevent access to data through a closure.

The default uses floats. For exact arithmetic supply integers, `Decimal` or `Fraction` values and return the same types. Decimal JSON can be read with `parse_float=Decimal`. Exact mode rejects floating-point values and the [SQLite journal](src/leanresearch/journal.py) preserves fractions as strings.

## Use the skill

Give an agent the [skill file](skills/leanresearch/SKILL.md) alongside a research question. Include the tool examples above when the package is available. The [benchmark guide](benchmarks/gauge/tools.md) records the exact pre-pilot interface presented to C. The default installation and direct tool calls work without an orchestration framework or API key.

## Review a research proposal

The optional [reviewed workflow](docs/reviewed.md) starts with observations
and keeps the initial explanation out of discovery. An agent prioritizes the
queue. Each proposal gets a research dossier with its claim, checks, design,
measurement and challenger comments. Reviewers can advise, qualify a claim,
request a small diagnostic or stop for repair. Only a proposed winner with
outstanding concerns needs an extra review before the runner freezes the choice.

Try the [offline example](examples/gauge_reviewed.py) from a checkout.

```sh
.venv/bin/python -m pip install -e '.[langgraph]'
.venv/bin/python -m examples.gauge_reviewed --run-id practice --pause
.venv/bin/leanresearch evidence .leanresearch/gauge-reviewed.db practice
.venv/bin/python -m examples.gauge_reviewed --run-id practice --resume
```

The example rejects a fitted rule before spending a backtest on it.
The winning dossier shows why a lower pooled error supports a narrower
claim than improvement on every gauge. Use the
[12-case screening exercise](benchmarks/screening/README.md) to check a
reviewer's judgment separately, including whether it accepts unusual ideas
that have a clear test.

## Run C with LangGraph (optional)

Use the [checkpointed runner](docs/graph.md) when a research run needs an enforced tool budget, interruption recovery or a pause before confirmation. The agent still chooses each action. This offline example uses a deterministic policy so you can inspect the behavior without a model provider.

```sh
.venv/bin/python -m pip install -e '.[langgraph]'
.venv/bin/python -m examples.gauge_graph --run-id practice --pause
.venv/bin/leanresearch evidence .leanresearch/gauge-graph.db practice
.venv/bin/python -m examples.gauge_graph --run-id practice --resume
```

Use a new run ID for a fresh investigation. The public gauge data are practice material. The [example](examples/gauge_graph.py) demonstrates routing and recovery, with no claim that orchestration improves research outcomes.

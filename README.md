# leanresearch

**Turn a problem into a model you can explain and test.**

A [research skill](skills/leanresearch/SKILL.md) and independent Python tools for investigating mathematical models. The agent chooses what to try next. Each tool works on its own.

| Tool | What it does | Evidence to keep |
| --- | --- | --- |
| [Discovery](src/leanresearch/discovery.py) | Query Lean Finder or search archived declarations locally | Exact query, Mathlib version, retrieval time, ranks, statements and links |
| [Verification](src/leanresearch/verification.py) | Test logical consequences and feasibility with Z3 | Premises, test formula, outcome and exact variable assignments when available |
| [Experiments](src/leanresearch/experiments.py) | Compare forecasting rules on matched historical windows | Data fingerprint, forecast counts, baseline and per-series errors |

## Organize local research

The [agent-directed toolkit](docs/tools.md) is the default when you invoke `$leanresearch`. Choose a tool when it could change the decision. Calls automatically record evidence in your workspace. Link a check or an experiment to an earlier observation and read the resulting dossier later.

```python
from leanresearch import research

study = research.open("sensors", "trend", question="Does extrapolation reduce error?")
idea = study.hypothesis("Readings drift", prediction="One more step beats persistence")
print(study.dossier(idea["id"]))
```

[Run the comparison](docs/tools.md#run-a-small-comparison) or inspect the evidence with `leanresearch dossier sensors trend`. An independent challenge is available through a reviewer you provide. Use a new investigation for different inputs or goals.

For independent, expensive experiments, [optional parallel exploration](docs/tools.md#optional-parallel-exploration) runs a bounded batch with LangGraph and reuses completed results on restart.

For an enforced review sequence, request [workflow B](skills/leanresearch/reviewed.md) explicitly. Give it a [structured problem](docs/reviewed.md#connect-an-agent) or [start from a prompt](docs/reviewed.md#start-from-a-prompt). Inspect the inputs and clarify consequential choices before fixing an evaluation. Discovery alone can end with a shortlist of hypotheses.

For empirical research, B tests competing explanations with small experiments. Its [research handoff](docs/reviewed.md#hand-research-to-a-developer) ranks directions worth developing, links each to reviewed evidence and suggests a next test. A useful negative result can guide that decision.

In **B → A**, a fresh agent with the skill alone takes over development. A checks the prototypes, reproduces their measurements and can refine, combine or discard them. Both agents share one budget. Keep the final evaluation sealed until A freezes its choice.

The toolkit also supports [proofs and computations](examples/direct_evidence.py). Hosts that independently confirm a frozen nominee can retrieve a [solution proposal](docs/reviewed.md#read-the-solution-proposal).

[Use the same workspace across repositories](docs/projects.md). Choose a private data directory with `leanresearch configure /path/to/leanresearch` and inspect it with `leanresearch home`. The [managed workflow](docs/projects.md#run-workflow-b) registers studies, preserves interruptions and keeps reports with their evidence. `leanresearch summary` separates new investigations from historical work. Without configuration, storage defaults to `.leanresearch/` in the current directory.

## Benchmark the workflow

To measure the agent-directed path, [compare it with the previous skill alone](skills/benchmark-leanresearch/SKILL.md#compare-agent-directed-research-with-the-previous-skill) on fresh, matched inputs.

The [gauge benchmark](benchmarks/gauge/README.md) compares two ways of running the same agent. Its standalone B trial still submits a frozen nomination. To measure the value of the research handoff, compare A alone with B → A on the same task and total allowance.

| Arm | What the agent uses |
| --- | --- |
| **A · Skill** | The current research skill, Python, Z3 and a shared Lean Finder search command |
| **B · Reviewed workflow** | Everything in A plus the three leanresearch tools and the [LangGraph dossier workflow](docs/reviewed.md) |

Use matched tasks, model settings and budgets. Both arms can send new public mathematical questions via `./step search` between planning and submission. Each trial archives its own responses and runs its Python programs offline. Use `--offline` when staging a frozen exercise. The published gauge traces are for practice. [Reproduce the earlier studies from Git](benchmarks/gauge/README.md#reproduce-published-results) with their original definitions.

## Contribute

Start with [AGENTS.md](AGENTS.md) for agent tasks or [CONTRIBUTING.md](CONTRIBUTING.md) for the GitHub workflow. From a clone, run `make setup` and `make check` to exercise the installed CLI, tests and independent benchmark scorer. Use [GitHub Issues](https://github.com/stefan-nikolov96/leanresearch/issues) for bugs, proposals and research questions.

## Run locally

Use Python 3.10 or later. These commands start in the repository root. After installation, the examples and tests run offline.

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
python examples/gauge.py
python -m unittest -q
```

[The gauge example](examples/gauge.py) retrieves a mathematical lead, refutes a proposed guarantee, compares 60 admissible forecasts, checks the winner, then opens the holdout. It prints a run identifier. Use it to export the local evidence journal as JSON.

```sh
leanresearch evidence .leanresearch/gauge.db RUN_ID
```

For a smaller example using only the standard library, run `python3 examples/momentum.py`. It enumerates 512 paths to establish when repeating a previous move beats predicting no change.

## Find mathematical results

Use Lean Finder while the choice of model or test is open. Suppose a fit oscillates sharply between known points. Could another model preserve a sensitivity bound between observations? Translate the question into a mathematical relation and search for it.

```sh
leanresearch search "A real-valued Lipschitz function on a subset of a metric space extends to the whole space with the same Lipschitz constant."
```

**Search goes online on a cache miss.** The CLI and Python send the question, Mathlib version and requested result count to the public [Lean Finder](https://github.com/delta-lab-ai/lean-finder) proxy. Use abstract mathematical statements. Keep private data, project details, code and evaluation results out of queries.

```python
from leanresearch.discovery import search

result = search("When does a Lipschitz map to the real numbers admit a Lipschitz extension?")
for hit in result.hits:
    print(hit.rank, hit.formal_name, hit.type)
```

Inspect the hypotheses. A result such as [`LipschitzOnWith.extend_real`](https://leanprover-community.github.io/mathlib4_docs/find/?pattern=LipschitzOnWith.extend_real#doc) suggests checking the known points pairwise before fitting. If a pair violates the proposed bound, reconsider exact interpolation. Otherwise compare a bounded extension against the current fit on common development points. See the [worked decision](docs/research-protocol.md#from-observation-to-new-experiment). If the results miss the condition you need, refine the statement and search again.

The default library is `.leanresearch/library`. The same query, version and result count reuse the exact response, including empty results. Use `--cache` for a study-specific directory and `--refresh` only to replace an existing response. `--online` remains accepted. In Python, pass `cache=path` to choose the directory or `refresh=True` to replace the saved result.

For restricted work use `--offline` or Python’s `online=False` for one lookup or set `LEANRESEARCH_OFFLINE=1` for the process. This disables the built-in client's network access even with `--online`. An offline miss is reported explicitly. `match` always uses local term overlap. It cannot discover a new declaration. For example, these commands use the bundled practice library.

```sh
leanresearch search "Triangle inequality for the absolute value of a sum of two real numbers." --offline --cache benchmarks/gauge/library
leanresearch match "absolute value sum" --cache benchmarks/gauge/library
```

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

Give an agent the [skill file](skills/leanresearch/SKILL.md) alongside a research question. Include the tool examples above when the package is available. The default installation and direct tool calls work without an orchestration framework or API key.

## Review a research proposal

The optional [reviewed workflow](docs/reviewed.md) starts with observations
and keeps the initial explanation out of discovery. Before proposing a test, the agent can ask Lean Finder about a named observation, inspect the hits, refine the question and link a proposal to a specific result. A reviewer can flag an unexplained contrast without adding a proposal.
The runner can [search several questions concurrently](docs/reviewed.md#parallel-search-and-recovery),
recover saved results independently and keep citations in request order.
The agent weighs the strongest open opportunity against its preferred action.
Discovery saves competing hypotheses in a pool. At the next decision the
agent shortlists a few, promotes one and keeps the others available. It
reuses that order until evidence changes the choice or the shortlist empties.
The policy decides when to finish. Callback counts are recorded for analysis.
Each promoted proposal gets a research dossier with its claim, checks, design,
measurement and challenger comments. Reviewers can advise, qualify a claim,
request a targeted diagnostic on saved outputs or stop for repair. The next
decision records what the diagnostic changed. The same reviews can question
a capped score or suggest an alternative mechanism. The researcher can defend
the current choice or reopen comparison while keeping a valid result.

A valid experiment can refute a prediction and still meet the original
decision rule. Any failed mandatory criterion rules out nomination.
An independent reviewer audits consequential changes, a sample of routine
screens and each research handoff or nomination. The reviewer weighs the
strongest rival and states what the evidence supports.

Use [Study](docs/reviewed.md#hand-off-a-decision) to send a decision to
another agent or a person. The [offline example](examples/pending_review.py)
saves a selection audit, exits and accepts the reply in a later process.
Inline reviewers can [correct a missing citation](docs/reviewed.md#correct-a-review)
at the same step with `interactive=True`.

To [revisit a research decision](docs/reviewed.md#branch-from-a-checkpoint),
inspect the saved study and fork a new run at that decision. Use
[`run_branches`](docs/reviewed.md#run-branches-in-parallel) to explore several
choices concurrently. To let the policy [choose when to branch](docs/reviewed.md#let-the-policy-choose-when-to-branch),
set `exploration_concurrency=2`. The [offline example](examples/branch_study.py)
detects reversals in the readings, compares two forecasts, then
[uses their measurements](docs/reviewed.md#bring-branch-evidence-back-to-a-decision)
to choose which forecast the parent should test. The holdout stays sealed.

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

## Measure workflow overhead

With the same LangGraph installation, run the [offline protocol checks](benchmarks/protocol.py).

```sh
.venv/bin/python -m benchmarks.protocol --repeat 3
.venv/bin/python -m benchmarks.protocol --repeat 3 --split
```

The three cases refute a bound before spending a trial, reconsider a rival
after a challenge, and confirm a good first choice. The second command requests
each planning step separately. Both use the same five development points,
scripted decisions, mandatory reviews and a fresh database for every repeat.
Routine audit sampling is off. Repeats must agree.

Compare winners, total absolute errors, experiment IDs, audits and confirmations
before comparing costs. `decisions` counts policy, screen and audit replies.
`in` and `out` count compact JSON bytes for those exchanges. `callbacks` also
counts tool calls and excludes final confirmation. These measurements describe
the protocol. Measuring agent quality, token use or latency requires fresh trials.

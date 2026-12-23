# Organize research by project

A [project](../GLOSSARY.md) groups related problems. A **problem** states the desired outcome, constraints and acceptance rule. An **investigation** asks one question about it. A useful negative result can end the investigation or suggest a new test in a [research handoff](reviewed.md#hand-research-to-a-developer).

Keep a matched comparison in one investigation with separate runs for each arm. Give a follow-up with a new question or new evaluation conditions its own investigation. A pause and resume keep the same run.

## Choose a data root

The workspace owns research data across repositories. Choose an existing private local directory or a new directory under an existing parent. Use a filesystem that supports SQLite and POSIX file locking.

```sh
leanresearch configure /mnt/data/leanresearch
leanresearch home
leanresearch project list
leanresearch project check
```

Resolution order is the global `--root DIR` before the command, `LEANRESEARCH_HOME`, the user setting in `$XDG_CONFIG_HOME/leanresearch/config.json` (normally under `~/.config`), then `.leanresearch` in the current directory. The configured path is absolute. An unavailable configured directory raises an error. Configuration selects a location and leaves existing files in place. `leanresearch project --root DIR` still takes the **catalog directory** directly for older callers. `--cache` overrides the shared search library. Low-level `Study` with an explicit database keeps its existing behavior.

```text
<root>/
  datasets/<sha256>                 read-only snapshot bytes
  library/                          shared Lean Finder responses
  projects/<project>/
    problems/                       optional reusable acceptance rules
    memory.json                     optional curated lessons linked to direct runs
    datasets/<snapshot>/            manifest and relative links to bytes
    investigations/<investigation>/
      investigation.json
      feedback.jsonl                optional user observations
      work/
        runs/<run>/                 record.json, study.sqlite, result.json, library/
        results/                    reports, notebooks and visualizations
  scratch/                          disposable work
```

The root can hold private raw data, prompts, decisions and sealed tests. Give participants only the appropriate packet and approved inputs. Keep the root out of Git. Expose a private root as writable to the host when running in a sandbox. If a mount is read-only, request access to the intended workspace.

## Start with the agent-directed tools

The [standalone tools](tools.md) can search for mathematics, check a claim or retrieve a lesson without opening an investigation. Journaled tools use the configured root and the same project, snapshot and run IDs as reviewed work. Run `research.open` with a question to start and omit the question to reopen. Its SQLite journal contains linked evidence. A direct run has no reviewed `result.json` or nomination. Choose another run ID for a different workflow.

Install the base package with `pip install .` for direct use. To also run the reviewed workflow, install the LangGraph extra on the host. For Codex, make the CLI available on PATH and link the checkout’s skill into the user skills directory once. From the repository root on a POSIX host with Python 3.10+ and pip, one installation option is

```sh
python3 -m venv "$HOME/.local/share/leanresearch"
"$HOME/.local/share/leanresearch/bin/python" -m pip install .
mkdir -p "$HOME/.local/bin" "$HOME/.agents/skills"
ln -s "$HOME/.local/share/leanresearch/bin/leanresearch" "$HOME/.local/bin/leanresearch"
ln -s "$PWD/skills/leanresearch" "$HOME/.agents/skills/leanresearch"
```

Invoke `$leanresearch` with the research question in a fresh session to let the agent choose tools.

## Run the reviewed workflow

Ask explicitly for `$leanresearch reviewed workflow` to use [the reviewed protocol](../skills/leanresearch/reviewed.md). The agent hosts decisions and keeps independent contexts separate. For discovery alone, the CLI starts a reviewed study and prints paths and the pending packet. Supply a JSON reply on stdin for each request. Below, replace REQUEST_ID with the current ID. Use [the prompt protocol](reviewed.md#start-from-a-prompt) for each phase.

```sh
leanresearch start lake seasonal --prompt 'Which mechanisms could explain the seasonal change?'
leanresearch pending lake seasonal
leanresearch submit lake seasonal REQUEST_ID < reply.json
leanresearch resume lake seasonal
```

A new project is created when needed. Use `--offline` on start to restrict lookups to saved responses. Use the same `--run NAME` throughout for an additional attempt within an investigation, otherwise the ID is `main`. Resume a known ID after interruption. Never restart to answer a pending prompt. A changed question, dataset split or acceptance rule needs a new investigation. Rejected, failed or interrupted attempts are evidence. The CLI has no model or arbitrary code executor.

For an experiment, computation or proof, construct the trusted tools before starting and use the Python interface. The interpreter in `leanresearch home` has the installed package.

```python
from leanresearch.workspace import Workspace

workspace = Workspace()
run = workspace.open("lake", "predict", problem=problem, datasets=["spring"], tools=tools)
result = run.start()
while packet := result.get("pending"):
    reply = dispatch(packet)  # Host sends the packet to its assigned actor.
    result = run.submit(packet["id"], reply)
if result["status"] == "handoff":
    directions = result["handoff"]["directions"]
```

Use the same trusted callbacks and study options on reopen. Supply either `prompt` or `problem` for start, and omit it to recover the saved request. Consult [the tool contracts](reviewed.md#tools). Write per-run programs and measurements under `run.path`. The host records packets, decisions, checks, supplied measurements and timing through the journal and latest run result. Put finished work in `run.results`. Export selected copies only when asked. Adapt relative inputs and check the exported copy at the destination. Later changes are independent. There is no repository binding or synchronization.

### Pass the research to A

For managed empirical work without a confirmation callback, B can finish with an audited research handoff. The host can retrieve it later from the same run with `leanresearch handoff DATABASE RUN`. For the example above, the database is `run.path / "study.sqlite"` and the run ID is `main`.

Give A a fresh workspace with the agreed brief, allowed development inputs, handoff and referenced prototypes. Check relative paths and SHA-256 digests before copying files. The handoff command reads evidence only. The host supplies the files and starts A separately. Keep the full journal, prior investigations and evaluation data private.

## Capture inputs and follow up

```sh
leanresearch project init lake --title "Lake dynamics"
leanresearch project snapshot lake spring path/to/inputs --source "Meter readings and split definition"
leanresearch start lake diurnal --dataset spring --prompt 'What drives the daily cycle?'
leanresearch feedback lake diurnal --useful yes --note "Used the suggested diagnostic"
leanresearch feedback lake diurnal --implemented no
leanresearch summary lake
```

Run init only for a new project. Snapshot a regular file or a directory of regular files. Use the directory when a manifest references other files. Only supplied bytes are copied. Source changes leave snapshots intact. Changed inputs need a new ID. `project dataset` and `project investigate --link` retain the older in-place linking behavior for trusted external records.

Feedback is optional and user-supplied. The latest answer to each field counts. The host can inspect `summary` after 10–15 new investigations. It separates managed studies from archived or mixed records, lists known coverage, and reports what agents said changed. Indexed experiments and journal events overlap. Timing covers recorded attempts, including retries. Unknown worker time remains unknown. Review outcomes and feedback separately before drawing conclusions about usefulness.

## Move a workspace

Pause writers, copy the complete root including hidden files and relative links, and validate the **copy** with `leanresearch --root NEW project check` and `leanresearch --root NEW summary`. Compare the old and new results. For legacy linked workspaces first copy the external targets, rebind work links, and pin inputs with their original digests. Check that copied links resolve inside the new location and that the underlying data of split manifests are present. Verify file hashes and SQLite integrity before selecting the new root. Preserve the source for rollback. Frozen programs may require their original checkout or interpreter even after the evidence is portable.

## Register a project manually

From the repository root after `make setup`, try the public practice data.

```sh
.venv/bin/leanresearch project init gauges --title "Gauge forecasts"
.venv/bin/leanresearch project problem gauges errors \
  --metric mae --baseline persistence \
  --objective "Improve one-step forecasts" \
  --constraints "Unit input errors may change a forecast by at most 1.4" \
  --acceptance "Lower pooled MAE than persistence on matched held-out origins"
.venv/bin/leanresearch project snapshot gauges development benchmarks/gauge/development.json --source "Published gauge development traces"
.venv/bin/leanresearch project investigate gauges sensitivity --problem errors \
  --question "Can we beat persistence within the sensitivity bound?" --dataset development
.venv/bin/leanresearch project list
.venv/bin/leanresearch project show gauges sensitivity
.venv/bin/leanresearch project check gauges
```

All commands print JSON. Use `project --root DIR` before the subcommand for a different local catalog. Use letters, digits, hyphens and underscores in IDs, beginning with a letter or digit. Existing IDs cannot be overwritten.

```text
<root>/projects/gauges/
  project.json
  problems/errors/problem.json
  datasets/development/
    dataset.json       source and SHA-256
    input              relative link to the snapshot bytes
  investigations/sensitivity/
    investigation.json
    work/              files produced or used by the host
```

Register a file or a split manifest per snapshot. Repeat `--dataset` for several inputs. The digest covers the registered file only. For a manifest, use the study’s own verifier to check the files it names. Keep earlier inputs available under their original paths. Register changed inputs under a new ID.

## Bring existing work into the catalog

Add `--link PATH` to `project investigate` to point `work` at a trusted existing directory. The tool creates a relative symbolic link and leaves that directory in place. Keep the linked work and its dependencies when moving or backing up the catalog. For new work, use the regular `work/` directory created by the command. The host chooses how to organize its contents.

The host maintains `investigation.json`. Fill the empty sections as work finishes. Existing investigations can omit `problem`. To group one, create the problem and add its ID to the manifest. Preserve the original study conditions. Here is a completed record for a hypothetical run with a journal.

```json
{
  "problem": "errors",
  "question": "Can we beat persistence within the sensitivity bound?",
  "datasets": ["development"],
  "runs": {
    "B": {
      "record": "B/events.jsonl",
      "journal": "B/state.sqlite",
      "run_id": "practice"
    }
  },
  "artifacts": {"scores": "report/errors.csv"},
  "findings": {
    "variation": {
      "kind": "observation",
      "text": "The pooled development improvement hid losses on two gauges.",
      "evidence": "scores",
      "run": "B"
    }
  }
}
```

- File references are relative to the investigation’s `work/`. Keep the original program, results, datasets and journal authoritative. Group any number of investigations under one project.
- A run requires a record, such as a log, saved answer or database. For a LeanResearch journal, supply both its path and the exact run ID. Two journals may use the same run ID. The catalog key identifies the run within its investigation.
- For saved experiments, add an `experiments` object to the run. Each entry maps an attempt ID to `program`, `result` and `sha256` of the program. Keep repeated attempts distinct and count shared branch history once. Index only experiments with original evidence. The index count can differ from journal event counts.
- A finding cites an artifact key. The optional run key narrows its scope. Choose `observation`, `result`, `hypothesis` or `question`. Include the conditions that limit reuse. A synthesis can have artifacts and findings with no runs.

The [Python API](../src/leanresearch/projects.py) also accepts these sections as keyword arguments to `Project.investigate` when registering existing work. For a new investigation, pass its workspace paths to the existing runner. No changes to the agent handoff or checkpoint format are needed.

## Use a saved problem in the reviewed workflow

A catalog is optional. [Run directly from a problem](reviewed.md#connect-an-agent) or use the same fields from the catalog. For example, after the commands above, pass this value as `problem=problem` to `Study` or `run_reviewed`.

```python
from leanresearch.config import data_root
from leanresearch.projects import Project

project = Project(data_root() / "projects", "gauges")
problem = project.describe()["problems"]["errors"]
```

Use a metric and baseline together for an empirical study. Use `--evidence proof` or `--evidence computation` without either field for a [direct check](reviewed.md#connect-an-agent). For a descriptive grouping of earlier studies, supply only the objective, constraints and acceptance rule. The Python API accepts `project.problem("errors", **problem)` including optional named `requirements`, numeric `criteria` and an empirical `metric_bound`. Keep the broader catalog private. Only the supplied problem reaches the workflow.

For a standalone study with independent confirmation, supply `confirm=confirm` to the host. An accepted nomination yields `result["solution"]`. To [retrieve a confirmed proposal](reviewed.md#read-the-solution-proposal) later, use the saved journal and run ID. The original run settings govern the result even if the project changes.

## Inspect and verify

`project list` summarizes the catalog. `project show PROJECT` includes the detailed records and can take one investigation ID. Both commands read manifests only. `project check` checks all projects or one named project. It checks paths, dataset and program hashes, journal run IDs, problem links and finding references. It never executes a submission or grades a claim. Use the original evaluator for replay.

Catalogs belong to the trusted research host. Keep them out of Git and out of participant workspaces. They can identify private data, prior decisions and confirmation artifacts. Give a participant only the inputs permitted by the study. A link provides navigation and confers no isolation. The workflow never loads earlier findings automatically.

# Organize research by project

A [project](../GLOSSARY.md) groups related problems. A **problem** states the desired outcome, constraints and acceptance rule. An **investigation** asks one question about it. A useful negative result can end the investigation. When evidence supports an approach, the host can prepare a **solution proposal** for supervised implementation.

Keep a matched comparison in one investigation with separate runs for each arm. Give a follow-up with a new question or new evaluation conditions its own investigation. A pause and resume keep the same run.

## Start a project

From the repository root after `make setup`, try the public practice data.

```sh
.venv/bin/leanresearch project init gauges --title "Gauge forecasts"
.venv/bin/leanresearch project problem gauges errors \
  --objective "Improve one-step forecasts" \
  --constraints "Unit input errors may change a forecast by at most 1.4" \
  --acceptance "Lower pooled MAE than persistence on matched held-out origins"
.venv/bin/leanresearch project dataset gauges development benchmarks/gauge/development.json --source "Published gauge development traces"
.venv/bin/leanresearch project investigate gauges sensitivity --problem errors \
  --question "Can we beat persistence within the sensitivity bound?" --dataset development
.venv/bin/leanresearch project list
.venv/bin/leanresearch project show gauges sensitivity
.venv/bin/leanresearch project check gauges
```

All commands print JSON. Use `project --root DIR` before the subcommand for a different local catalog. Use letters, digits, hyphens and underscores in IDs, beginning with a letter or digit. Existing IDs cannot be overwritten.

```text
.leanresearch/projects/gauges/
  project.json
  problems/errors/problem.json
  datasets/development/
    dataset.json       source and SHA-256
    input              relative link to the original file
  investigations/sensitivity/
    investigation.json
    work/              files produced or used by the host
    proposals/equal/proposal.json    optional, created by project propose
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

## Prepare a solution proposal

The host decides whether to prepare a handoff. The workflow never promotes a research candidate automatically. Link the investigation to a problem first. For the hypothetical study above, the host could write this JSON to `brief.json` after the reviewed run freezes candidate `two`.

```json
{
  "run": "B",
  "candidate": "two",
  "approach": "Extrapolate the two-step trend.",
  "representation": "Forecast x(t) + (x(t) - x(t-2)) / 5.",
  "assumptions": "Even spacing and absolute input errors at most one.",
  "validation": "Pooled development MAE improved against persistence.",
  "guarantees": "Input errors change the forecast by at most 6/5 + 1/5 = 1.4.",
  "limitations": "Two gauges had higher development MAE.",
  "implementation": "Keep the last three readings in time order. Flag missing intervals.",
  "acceptance_tests": "Check both extreme error signs and replay matched held-out origins.",
  "evidence": ["scores"]
}
```

```sh
.venv/bin/leanresearch project propose gauges sensitivity equal brief.json
.venv/bin/leanresearch project handoff gauges sensitivity equal
```

Cite one or more distinct artifact keys. Include the source `run` if the investigation has runs. Optionally add `alternatives`, `guarantees` and an `experiment` ID from that run to link a proof of concept. A mathematical argument can stand on its own with a supporting artifact.

| Source | When the host can export | Handoff basis |
| --- | --- | --- |
| Reviewed journal | The named `candidate` matches the frozen nomination, the selection audit advanced it to freeze and the confirmation evaluator accepted it. A pending or declined nomination can remain a draft. | `confirmed` |
| Run without a journal or artifact-only investigation | The host has assessed the evidence and registered the proposal. Omit `candidate`. | `host` |

The JSON handoff includes the problem, question, proposal, dataset IDs, cited paths relative to `work/` and any linked experiment. It omits the private confirmation payload. Confirmation applies to the frozen candidate. The host still checks whether the written claims, cited files and implementation guidance faithfully represent that candidate. A handoff authorizes no deployment.

## Inspect and verify

`project list` summarizes the catalog. `project show PROJECT` includes the detailed records and can take one investigation ID. Both commands read manifests only. `project check` checks all projects or one named project. It checks paths, dataset and program hashes, journal run IDs, problem links, finding references and proposal citations. A valid catalog can contain drafts. It never executes a submission or grades a claim. Use the original evaluator for replay.

Catalogs belong to the trusted research host. Keep them out of Git and out of participant workspaces. They can identify private data, prior decisions and confirmation artifacts. Give a participant only the inputs permitted by the study. A link provides navigation and confers no isolation. The workflow never loads earlier findings automatically.

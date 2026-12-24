#!/usr/bin/env python3
"""Exercise the installed CLI and the offline gauge example from a fresh database."""
import argparse
from importlib.metadata import version
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory, mkdtemp

import z3

import leanresearch
from leanresearch import research
from leanresearch.projects import Project
from leanresearch.verification import Check, replay

ROOT = Path(__file__).resolve().parents[1]
CLI = Path(sys.executable).with_name("leanresearch")
LIBRARY = ROOT / "benchmarks/gauge/library"


def require(condition, message):
    if not condition:
        raise SystemExit(message)


def doctor():
    package = Path(leanresearch.__file__).resolve().parent
    require(package == ROOT / "src/leanresearch", "Unexpected package location. Run make setup.")
    require(CLI.is_file(), "Missing console script. Run make setup.")
    require(any(LIBRARY.glob("*.json")), "Missing saved Lean Finder results")
    subprocess.run([CLI, "--help"], check=True, stdout=subprocess.DEVNULL)
    print(f"Python {sys.version.split()[0]} | Z3 {z3.get_version_string()}")
    print(f"leanresearch {version('leanresearch')} | {package}")


def verify():
    parent = ROOT / ".leanresearch" / "scratch"
    parent.mkdir(parents=True, exist_ok=True)
    evidence = Path(mkdtemp(prefix="verify.", dir=parent))
    print("Verification evidence in", evidence, flush=True)

    def drive(name, *args, expected=0):
        cmd = [str(arg) for arg in args]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        (evidence / f"{name}.json").write_text(
            json.dumps(
                dict(command=cmd, exit=proc.returncode, stdout=proc.stdout, stderr=proc.stderr),
                ensure_ascii=False,
                indent=2,
            )
            + "\n"
        )
        require(proc.returncode == expected, f"{name} exited {proc.returncode}. {proc.stderr}")
        return proc

    query = "Triangle inequality for the absolute value of a sum of two real numbers."
    hit = drive("search", CLI, "search", query, "--offline", "--cache", LIBRARY)
    response = json.loads(hit.stdout)
    require(
        response["query"] == query and response["hits"][0]["formal_name"] == "AbsoluteValue.add_le",
        "The exact search lost its source or rank",
    )
    matches = drive("match", CLI, "match", "absolute value sum", "--cache", LIBRARY)
    require(
        any(
            m["hit"]["formal_name"] == "Finset.abs_sum_le_sum_abs"
            for m in json.loads(matches.stdout)
        ),
        "Missing finite sum declaration",
    )

    with TemporaryDirectory() as tmp:
        db = Path(tmp) / "gauge.db"
        miss = drive("miss", CLI, "search", query, "--offline", "--cache", tmp, expected=2)
        require(
            "not cached" in miss.stderr and not list(Path(tmp).iterdir()),
            "An offline miss should leave the empty cache untouched",
        )
        demo = drive("gauge", sys.executable, ROOT / "examples/gauge.py", "--db", db)
        run_id = demo.stdout.splitlines()[-1].split()[-1]
        require(db.is_file(), "The example did not create an evidence database")
        export = drive("export", CLI, "evidence", db, run_id)
        events = json.loads(export.stdout)
        (evidence / "evidence.json").write_text(export.stdout)

        root = Path(tmp) / "projects"
        project = Project(root, "gauges")
        project.create("Gauge forecasts")
        project.dataset("development", LIBRARY.parent / "development.json", "Public traces")
        project.investigate(
            "sensitivity",
            "Does extrapolation beat persistence?",
            ["development"],
            work=evidence,
            runs={"demo": {"record": "evidence.json"}},
        )
        checked = drive("catalog", CLI, "project", "--root", root, "check", "gauges")
        index = json.loads(checked.stdout)["gauges"]["investigations"]
        require(index["sensitivity"]["runs"] == ["demo"], "Missing catalog run")

        study = research.open("gauges", "offset", question="Does offset help?", root=tmp)

        def measure(offset):
            return dict(loss=4 - offset, dataset="gauge", split="dev", objective="loss")

        study.experiment(0, run=measure, key="base")
        study.experiment(1, run=measure, key="trial")
        local = (CLI, "--root", tmp)
        hits = drive("recall", *local, "recall", "gauges", "loss", "--source", "experiment")
        ids = [row["source"]["entry_id"] for row in json.loads(hits.stdout)]
        require(ids == ["base", "trial"], "Recall did not recover both saved measurements")
        comparison = drive(
            "compare",
            *local,
            "compare",
            "gauges",
            "offset",
            *ids,
            "--analyze",
            "--minimize",
            "loss",
        )
        report = json.loads(comparison.stdout)
        require(
            report["baseline"] == "base"
            and report["comparisons"][0]["metrics"]["loss"] == dict(delta=-1, percent=-25)
            and report["sensitivity"][0]["ids"] == ids
            and len(study.entries()) == 2,
            "Saved comparison changed the evidence or lost the measured difference",
        )

    require(
        [e["kind"] for e in events]
        == ["discovery", "verification", "experiment", "verification", "selection", "experiment"]
        and all(e["run"] == run_id for e in events),
        "Unexpected or incomplete evidence journal",
    )
    _, small, fit, guarantee, selected, test = [e["data"] for e in events]
    for record, expected in ((small, "refuted"), (guarantee, "proved")):
        require(record["status"] == replay(Check(**record)) == expected, "Solver replay disagrees")
    require(
        selected == {"p": 2, "q": 2, "metric": "mae"} and len(fit["scores"]) == 60,
        "Unexpected development winner or candidate count",
    )
    require(
        sum(fit["counts"].values()) == 246
        and sum(test["counts"].values()) == 495
        and test["scores"]["selected"]["mae"] == "96841/123750"
        and test["scores"]["persistence"]["mae"] == "3656/4125",
        "Forecast origins or holdout errors changed",
    )
    print(
        "Verified local search, recall, comparison, solver replay, exact forecasts and six exported events."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--doctor", action="store_true")
    args = parser.parse_args()
    doctor()
    if not args.doctor:
        verify()

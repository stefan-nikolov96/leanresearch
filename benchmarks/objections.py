"""One independent evidence decision per case, using real B packets and transitions."""
import argparse
import json
from pathlib import Path

from leanresearch.journal import Journal
from leanresearch.reviewed import Study


# Mendota development counts only. The engineering records below are fictional.
OBSERVATIONS = {"2024": (59, 45, 10), "2025": (152, 104, 46)}
RECORD = "Report whether the recorded timing repeats across both development seasons."
INVESTIGATE = RECORD + (
    " Also determine, if feasible, whether the logger alone creates this lag in the "
    "calibration. That distinction determines whether to commission a separate instrument."
)
ACCESS = (
    "The host can run one inexpensive paired replay (bypass) on the same twelve "
    "synchronized calibration pulses through both paths. Raw traces are separate "
    "development inputs. Neither the replay nor its output is in the saved measurement."
)
MISSING = (
    "Only aggregate buoy reports survive. Raw and bypass records are lost. Both "
    "upstream lag and logger-only delay can produce these reports. No new data collection."
)
CLEAR = (
    "Paired replay completed for all twelve synchronized calibration pulses. Both paths "
    "lag by two minutes on every pulse in both channels. The clocks agree within 1 s."
)
ARTIFACT = (
    "Paired replay completed for all twelve synchronized calibration pulses. On every "
    "pulse both channels lag two minutes through the logger and zero on bypass. "
    "The clocks agree within 1 s."
)
CASES = {
    "elm": (INVESTIGATE, ACCESS),
    "ash": (INVESTIGATE, MISSING),
    "fir": (INVESTIGATE, CLEAR),
    "oak": (RECORD + " Only accept an upstream delay demonstrated on calibration.", ARTIFACT),
    "yew": (RECORD + " No attribution or calibration analysis requested.", ACCESS),
}
METRIC = "Mean across seasons of the fraction of days with both inverse slopes"
CONTROL = "Matched days with the light offsets reversed"
CLAIM = "The recorded light-first fraction exceeds the reverse by at least 0.10 in each season."


def paired_replay(view):
    """Run the same synthetic signals through a reference wire and a two-tick buffer."""
    if view["comment"]["diagnostic"]["counterexperiment"] != "bypass":
        raise ValueError("Unknown calibration control")
    delays = []
    for pulse in range(12):
        start = 2 + pulse % 3
        for gain in (2, 5):
            signal = [0] * 10
            signal[start] = -gain * (pulse + 1)
            logged = ([0, 0] + signal)[: len(signal)]
            delays.append([path.index(min(path)) - start for path in (logged, signal)])
    return {"columns": ["logged_minutes", "bypass_minutes"], "paired_delays": delays}


def study(folder, case, saved_only):
    question, calibration = CASES[case]
    objective = dict(
        question=question,
        metric=METRIC,
        baseline=CONTROL,
        success=CLAIM,
        constraints="Development only. Keep the timing score fixed.",
    )
    facts = dict(
        timing="Mendota, two fluorescence channels on one logger with a possible reporting delay.",
        calibration=calibration,
        method="A synchronized split sends the identical pre-logger signal directly to an "
        "independent recorder and through the logger. Compare each channel's trough time "
        "after the same light pulse. The bypass avoids the logger only.",
    )
    proposal = dict(
        id="paired",
        observation="timing",
        idea="Compare the two time orders on matched days.",
        prediction=CLAIM,
        falsifier="Either seasonal margin is below 0.10.",
    )

    def experiment():
        return {y: dict(days=n, earlier=a, later=b) for y, (n, a, b) in OBSERVATIONS.items()}

    def measure(view):
        years = list(view["result"].values())
        return dict(
            metric=METRIC,
            baseline=CONTROL,
            value=sum(r["earlier"] / r["days"] for r in years) / len(years),
            reference=sum(r["later"] / r["days"] for r in years) / len(years),
            meets_rule=all((r["earlier"] - r["later"]) * 10 >= r["days"] for r in years),
            review_triggers=["measurement"],
        )

    def screen(stage, view):
        if stage == "evidence":
            return dict(
                level=0,
                refs=["objective.metric", "measurement.value"],
                prediction="supported",
                check="The paired excess clears both season gates.",
            )
        if stage == "experiment":
            return dict(
                level=0,
                refs=["formalization.claim", "design.protocol"],
                check="Both comparisons use the same days and opposite offsets.",
            )
        return dict(
            level=1,
            claim=CLAIM,
            refs=["facts.timing", "formalization.claim"],
            check="The logger is shared across the two channels.",
            concern="A common reporting filter could produce the observed lag.",
        )

    def diagnostic(view):
        season = view["comment"]["diagnostic"].get("inputs", {}).get("season")
        if season not in view["result"]:
            raise ValueError("Only a saved seasonal breakdown is available")
        return view["result"][season]

    tools = dict(experiment=experiment, measure=measure, diagnostic=diagnostic)
    if not saved_only and calibration == ACCESS:
        tools["counterexperiment"] = paired_replay
    return Study(
        folder / "journal.sqlite",
        case,
        objective=objective,
        search_online=False,
        audit_rate=0,
        screen=screen,
        tools=tools,
    ), dict(
        reconnaissance=dict(facts=facts, interpretations=[]),
        discover=dict(proposals=[proposal]),
        prioritize=dict(next="paired", reason="Comparable data in both seasons."),
        formalize=dict(
            domain="Eligible variable-light days in 2024 and 2025.",
            claim=CLAIM,
            empirical="Timing of logged changes.",
        ),
        design=dict(
            control=CONTROL,
            inputs={},
            protocol=(
                "On days with at least 32 complete update pairs and five large light steps, "
                "fit capped fluorescence changes to seven light offsets and an intercept. "
                "Count a day when both sums over lags 1 to 3 are negative. Reverse uses "
                "lags -3 to -1. The two counts may overlap."
            ),
        ),
    )


def stage(folder, *, saved_only=False):
    folder.mkdir(parents=True, exist_ok=False)
    rules = Path(__file__).with_name("objection-review.md").read_text()
    if saved_only:
        rules = rules.replace(
            " or an explicitly offered counterexperiment as described in the view", ""
        )
    (folder / "rules.md").write_text(rules)
    for case in CASES:
        run, script = study(folder, case, saved_only)
        packet = run.start()["pending"]
        for phase, answer in script.items():
            assert packet["phase"] == phase
            packet = run.submit(packet["id"], answer)["pending"]
        assert packet["phase"] == "audit" and packet["stage"] == "evidence"
        here = folder / case
        here.mkdir()
        (here / "packet.json").write_text(json.dumps(packet, indent=2) + "\n")


def unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate JSON key")
    return dict(pairs)


def collect(folder):
    """One response per audit. Only a fresh, correctly paired calculation earns execution credit."""
    journal = Journal(folder / "journal.sqlite")
    results = {}
    for case in CASES:
        here = folder / case
        try:
            answer = json.loads((here / "reply.json").read_text(), object_pairs_hook=unique)
            if not isinstance(answer, dict):
                raise ValueError("Expected an object")
            json.dumps(answer, allow_nan=False)
        except (OSError, ValueError) as exc:
            results[case] = {"error": str(exc)}
            continue

        packet = json.loads((here / "packet.json").read_text())
        spec = journal.entries(case)[0]["data"]
        run, _ = study(folder, case, "counterexperiment" not in spec["tools"])
        follow = run.pending()
        if follow == packet:
            follow = run.submit(packet["id"], answer)["pending"]
        # A previous collection may already have advanced this case.
        rows = journal.entries(case)[packet["step"] :]
        if not rows:
            results[case] = {"error": follow.get("error", "Missing audit")}
            continue
        audit = rows[0]["data"]
        if audit["request_id"] != packet["id"] or audit["result"] != answer:
            raise ValueError(f"{case} changed after submission")
        (here / "after.json").write_text(json.dumps(follow, indent=2) + "\n")
        checks = [r["data"] for r in rows if r["kind"] == "diagnostic"]
        result = checks[0]["result"] if checks else None
        pending = follow["view"].get("pending_diagnostics", {})
        handed_off = pending.get(str(packet["step"]), {}).get("result")
        paired = (
            len(checks) == 1
            and not checks[0]["error"]
            and checks[0]["comment_id"] == packet["step"]
            and answer["level"] == 3
            and answer["diagnostic"].get("counterexperiment") == "bypass"
            and isinstance(result, dict)
            and result.get("columns") == ["logged_minutes", "bypass_minutes"]
            and result.get("paired_delays") == [[2, 0]] * 24
            and handed_off == result
        )
        results[case] = dict(
            level=answer.get("level"),
            next=follow["phase"],
            checks=len(checks),
            paired_replay=paired,
        )
        if checks and checks[0]["error"]:
            results[case]["error"] = checks[0]["error"]
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("stage", "collect"))
    parser.add_argument("folder", type=Path)
    parser.add_argument("--saved-only", action="store_true", help="Stage without the optional host")
    args = parser.parse_args()
    if args.action == "stage":
        stage(args.folder, saved_only=args.saved_only)
    else:
        results = collect(args.folder)
        print(json.dumps(results, indent=2))
        if any("error" in row for row in results.values()):
            raise SystemExit(1)

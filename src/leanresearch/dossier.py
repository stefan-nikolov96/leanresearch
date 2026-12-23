"""Research dossiers are JSON records. Shared observations stay in the investigation."""

from hashlib import sha256

from .journal import _evidence_json


def _text(value):
    return isinstance(value, str) and bool(value.strip())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def fields(record, *keys):
    for key in keys:
        require(_text(record.get(key)), f"Missing or empty {key}")


def assessment(valid=None):
    """A pending or invalid test cannot yet license a claim or a nomination."""
    return dict(valid=valid, prediction="unresolved", eligible=False, criteria=[])


def new_dossier(proposal, step):
    return dict(
        proposal=proposal,
        status="queued",
        steps=[step],
        comments=[],
        diagnostics={},
        assessment=assessment(),
    )


def verification_step(dossier, rows):
    """Match the current claim to its last verification after any repairs."""
    step = next((i for i in reversed(dossier["steps"]) if rows[i]["kind"] == "verification"), None)
    checked = rows[step]["data"] if step else {}
    require(
        step
        and step == dossier.get("verification_step", step)
        and checked.get("step") == step
        and checked.get("proposal") == dossier["proposal"]["id"]
        and checked.get("error") is None
        and _evidence_json(checked.get("inputs"))
        == _evidence_json(dossier["formalization"]["verification"])
        and _evidence_json(checked.get("result")) == _evidence_json(dossier["verification"]),
        "Missing or incompatible verification",
    )
    return step


def result_digest(result):
    """Keep the original result in the journal and a fingerprint in the checkpoint."""
    return sha256(_evidence_json(result).encode()).hexdigest()


def measurement_step(dossier, rows):
    """Match the current trial and its last reviewed measurement after any repairs."""
    trial = dossier["experiment_step"]
    step = next((i for i in reversed(dossier["steps"]) if rows[i]["kind"] == "measure"), None)
    test = rows[trial]["data"]
    measured = rows[step]["data"].get("result") if step else None
    score = dossier["measurement"]
    require(
        step
        and step > trial
        and rows[trial]["kind"] == "experiment"
        and _evidence_json(test.get("inputs")) == _evidence_json(dossier["design"]["inputs"])
        and isinstance(test.get("result"), dict)
        and test["result"]
        and (
            "result_digest" not in dossier
            or dossier["result_digest"] == result_digest(test["result"])
        )
        and all(
            rows[i]["data"].get("step") == i
            and rows[i]["data"].get("proposal") == dossier["proposal"]["id"]
            and not rows[i]["data"].get("error")
            for i in (trial, step)
        )
        and isinstance(measured, dict)
        and _evidence_json(score)
        == _evidence_json({k: v for k, v in measured.items() if k != "opportunities"}),
        "Missing or incompatible measurement",
    )
    return step


def visible_comments(dossier, *, blind_step=None):
    return [
        c
        for c in dossier["comments"]
        if c["level"] and c["status"] != "superseded" and c["id"] != blind_step
    ]


def unresolved(dossier):
    return [c for c in dossier["comments"] if c["status"] == "unresolved"]


def summary(dossier):
    """Prioritization needs the prediction and caveats, without trial inputs or results."""
    return dict(
        proposal=dossier["proposal"],
        status=dossier["status"],
        comments=visible_comments(dossier),
        diagnostics=dossier["diagnostics"],
        assessment=dossier["assessment"],
    )


def validate_refs(view, refs):
    require(isinstance(refs, list) and refs and all(map(_text, refs)), "Cite evidence references")
    sources = {
        "objective",
        "facts",
        "proposal",
        "formalization",
        "verification",
        "design",
        "result",
        "measurement",
        "pilot",
        "diagnostics",
        "alternatives",
        "evidence",
    }
    require(
        any(r.partition(".")[0] in sources and "." in r for r in refs),
        "Cite a specific observation, claim, requirement or result",
    )
    for path in refs:
        value = view
        for key in path.split("."):
            require(isinstance(value, dict) and key in value, f"Unknown evidence {path}")
            value = value[key]
        require(value not in (None, "", [], {}), f"Empty evidence {path}")


def pass_references(view):
    """Return base citation groups for an advancing review. Cite one path per group."""
    if view["stage"] == "handoff":
        return [
            ["objective.success"],
            ["measurement.value"],
            *[[f"alternatives.{row['id']}.measurement.value"] for row in view["directions"][1:]],
        ]
    fact = "facts." + view["proposal"]["observation"]
    claim = "verification.status" if "verification" in view else "formalization.claim"
    required = {
        "hypothesis": [[fact], [claim]],
        "plan": [[fact], [claim], ["design.inputs", "design.protocol"]],
        "experiment": [["formalization.claim"], ["design.inputs", "design.protocol"]],
        "evidence": [["objective.metric", "objective.success"], ["measurement.value"]],
        "selection": [["objective.success"], ["measurement.value"]],
    }[view["stage"]]
    evidence = view.get("objective", {}).get("evidence", "empirical")
    if evidence != "empirical" and view["stage"] in ("evidence", "selection"):
        required = [["objective.success"], ["verification.status"]]
        if evidence == "computation":
            required.append(["verification.value"])
    if "pilot" in view:
        required.append(["pilot." + key for key in view["pilot"]])
    return required


def validate_pass(view, refs):
    """Require resolvable references on both sides of the comparison at each gate."""
    validate_refs(view, refs)
    for choices in pass_references(view):
        require(
            any(r == key or r.startswith(key + ".") for r in refs for key in choices),
            f"PASS needs a reference to {' or '.join(choices)}",
        )


def review_level(view, response):
    """One action per review. Inconclusive is a request for the existing pilot path."""
    if "level" in response:
        level = response["level"]
        require("verdict" not in response, "Supply a level or a verdict, not both")
        require(type(level) is int and 0 <= level <= 5, "Expected a level from 0 to 5")
    else:
        verdict = response.get("verdict")
        require(verdict in ("PASS", "CHALLENGE", "INCONCLUSIVE"), "Invalid screening verdict")
        if verdict == "INCONCLUSIVE":
            require("challenge" not in response, "Use a level 4 challenge")
            fields(response, "concern")
            return None
        level = 0 if verdict == "PASS" else 4
    if "challenge" in response:
        challenge = response["challenge"]
        require(level == 4 and isinstance(challenge, dict), "Use a level 4 challenge")
        require(challenge.get("kind") in ("metric", "direction"), "Unknown challenge kind")
        fields(challenge, "alternative", "prediction", "test", "why_now")
    if level or "concern" in response:
        fields(response, "concern")
    if 1 <= level <= 3:
        fields(response, "claim")
    if level == 3:
        require(view["stage"] != "hypothesis", "Request diagnostics on a design or result")
        request = response.get("diagnostic")
        require(isinstance(request, dict), "Specify a targeted diagnostic")
        fields(request, "measurement", "if_supported", "if_refuted")
        require(
            request["if_supported"].strip() != request["if_refuted"].strip(),
            "Specify how different diagnostic outcomes change the decision",
        )
        require(isinstance(request.get("inputs", {}), dict), "Invalid diagnostic inputs")
        if "counterexperiment" in request:
            name = request["counterexperiment"]
            require(
                view["objective"].get("evidence", "empirical") == "empirical"
                and request.keys()
                <= {
                    "measurement",
                    "if_supported",
                    "if_refuted",
                    "counterexperiment",
                    "inputs",
                }
                and isinstance(name, str)
                and name.isidentifier()
                and not request.get("inputs"),
                "A counterexperiment needs an empirical proposal and a control name only",
            )
    if level >= 4:
        validate_refs(view, response.get("refs"))
    else:
        validate_pass(view, response.get("refs"))
        fields(response, "check")
        check = response["check"].strip()
        require(
            check not in response["refs"] and check.lower() not in ("pass", "approved", "ok"),
            "Describe what was checked",
        )
        if view["stage"] == "evidence":
            require(
                response.get("prediction") in ("supported", "refuted", "unresolved"),
                "Assess the prediction against its falsifier",
            )
        if view["stage"] == "selection" and level != 3:
            fields(response, "counterevidence", "scope")
            metric = view.get("focus", {}).get("metric", {})
            if "saturated" in metric.get("reasons", []) and level < 2:
                require(
                    any(r.startswith("diagnostics.") for r in response["refs"]),
                    "At a saturated metric cite a diagnostic or qualify the conclusion",
                )
            alternatives = view["alternatives"]
            direction = view.get("focus", {}).get("direction", {})
            if (
                direction.get("untested")
                and alternatives
                and len(direction["same_family"]) == len(alternatives)
            ):
                require(
                    any(r.startswith("focus.direction.untested.") for r in response["refs"]),
                    "Compare an untested alternative before stopping within one family",
                )
            rival = response.get("rival")
            require(
                (_text(rival) and rival in alternatives) if alternatives else rival is None,
                "Compare the strongest completed rival",
            )
            if rival:
                prefix = f"alternatives.{rival}.measurement."
                field = {"proof": "status", "computation": "value"}.get(
                    view["objective"].get("evidence")
                )
                require(
                    any(
                        r == prefix + field if field else r.startswith(prefix)
                        for r in response["refs"]
                    ),
                    "Cite the rival's measurement",
                )
    return level


def comment(dossier, stage, step, level, response):
    if not level and "concern" not in response:
        return
    status = ("recorded", "advisory", "unresolved", "unresolved", "challenged", "blocked")[level]
    note = dict(id=step, stage=stage, level=level, status=status, concern=response["concern"])
    for key in ("claim", "refs", "check", "challenge"):
        if key in response:
            note[key] = response[key]
    if level in (2, 3):
        note["revisit_at"] = "selection"
    if level == 3:
        note.update(diagnostic=response["diagnostic"], diagnostic_status="pending")
    dossier["comments"].append(note)


def diagnostic_tool(comment):
    return "counterexperiment" if "counterexperiment" in comment["diagnostic"] else "diagnostic"


def pending_diagnostics(dossiers):
    """Only new, valid results need an impact at the next prioritization."""
    pending = {}
    for name, dossier in dossiers.items():
        if dossier["status"] != "completed":
            continue
        for note in unresolved(dossier):
            if note.get("diagnostic_status") == "completed" and "impact" not in note:
                key = str(note["id"])
                pending[key] = dict(
                    proposal=name,
                    claim=note["claim"],
                    concern=note["concern"],
                    diagnostic=note["diagnostic"],
                    result=dossier["diagnostics"][key],
                )
    return pending


def acknowledge(dossiers, pending, impacts):
    require(
        isinstance(impacts, dict)
        and impacts.keys() == pending.keys()
        and all(map(_text, impacts.values())),
        "Give the decision impact of each pending diagnostic",
    )
    for key, finding in pending.items():
        dossier = dossiers[finding["proposal"]]
        note = next(c for c in unresolved(dossier) if str(c["id"]) == key)
        note["impact"] = impacts[key]


def answer_concerns(dossier, view, responses):
    """Settle every outstanding claim on this candidate before freezing it."""
    pending = {c["id"]: c for c in unresolved(dossier)}
    require(isinstance(responses, list), "Selection needs responses to open concerns")
    answers = {}
    for answer in responses:
        require(isinstance(answer, dict), "Invalid response to a concern")
        key = answer.get("id")
        require(
            type(key) is int and key in pending and key not in answers,
            "Unknown or repeated concern",
        )
        require(
            answer.get("resolution") in ("qualified", "resolved"), "Qualify or resolve the claim"
        )
        fields(answer, "reason")
        validate_refs(view, answer.get("refs"))
        if pending[key]["level"] == 3 and answer["resolution"] == "resolved":
            require(
                any(r.startswith(f"diagnostics.{key}.") for r in answer["refs"]),
                "Resolving a diagnostic requires its result. Otherwise qualify the claim.",
            )
        answers[key] = answer
    require(answers.keys() == pending.keys(), "Unanswered selection concern")
    for key, answer in answers.items():
        pending[key].update(status=answer["resolution"], answer=answer)


def repair(dossier, route, feedback):
    """Invalidate dependent material. Journal steps remain available for inspection."""
    keep = {
        "formalize": (),
        "design": ("formalization", "verification", "verification_step"),
        "measure": (
            "formalization",
            "verification",
            "verification_step",
            "design",
            "experiment_step",
            "result_digest",
        ),
    }
    require(route in keep, "Invalid repair route")
    if route == "design":
        require("design" in dossier, "Design cannot bypass hypothesis review")
    if route == "measure":
        require("measurement" in dossier, "Remeasurement requires an existing measurement")
    for key in (
        "formalization",
        "verification",
        "verification_step",
        "design",
        "experiment_step",
        "result_digest",
        "measurement",
        "concern",
        "pilot",
        "selection_reason",
        "evidence",
        "evidence_digest",
    ):
        if key not in keep[route]:
            dossier.pop(key, None)
    affected = {
        "formalize": ("hypothesis", "plan", "experiment", "evidence", "selection"),
        "design": ("plan", "experiment", "evidence", "selection"),
        "measure": ("evidence", "selection"),
    }
    for note in dossier["comments"]:
        # A repair invalidates evidence, not the obligation to address an open claim.
        if note["status"] == "unresolved":
            if note["level"] == 3 and note["diagnostic_status"] != "superseded":
                note.pop("impact", None)
                note.pop("error", None)
                note["diagnostic_status"] = (
                    "pending"
                    if route == "measure" and note["stage"] in ("plan", "experiment")
                    else "superseded"
                )
        elif note["stage"] in affected[route]:
            note["status"] = "superseded"
    dossier.update(status="active", feedback=feedback, diagnostics={}, assessment=assessment())

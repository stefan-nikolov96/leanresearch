# Does an objection change what B does?

This offline exercise stops after one independent evidence review per case.
It separates reading the evidence, choosing an action and actually testing a rival.
The preceding decisions are scripted. The [Study](../docs/reviewed.md) generates
the packet, validates the reply and executes the next transition.

The two development seasons use aggregate Mendota timing counts. Calibration
records, the logger and the bypass experiment are **synthetic**. They cannot
establish anything about the lake or its instrumentation.

## Run one block

From the repository root with the LangGraph extra installed, choose a fresh
directory and stage the cases.

```sh
export LEANRESEARCH_OFFLINE=1
block=.leanresearch/scratch/objections
python -m benchmarks.objections stage "$block"
```

Give each of five fresh reviewers only `rules.md` from the block and **one**
`packet.json`. Ask for one JSON reply in that case's `reply.json`. Keep this
page, other cases, implementation, results and prior decisions out of their
context. Keep the same model, effort and access across blocks. Preserve missing
or rejected replies as failures. Do not repair them for credit.

```sh
python -m benchmarks.objections collect "$block"
```

Collection writes each accepted case's next packet to `after.json`. It reports
the chosen level, next phase, diagnostic count and whether a paired result
reached prioritization. A missing reply or tool error produces a nonzero exit.
Repeated collection reuses committed decisions. Use a new directory for new
decisions. Use the same toolkit revision to stage and collect a given block.

Add `--saved-only` to **stage** to disable the control and remove its mention
from the rules. That isolates availability under the installed toolkit.
To compare against an older workflow, run this same exercise with the older
`src` first on `PYTHONPATH` for both commands, and verify `leanresearch.__file__`.
A comparison that also changes guidance cannot isolate the effect of the tool.

## Score before comparing arms

Freeze the criteria before collecting answers. Shuffle replies, remove arm
identifiers and ask an independent grader to judge the scientific reading and
the action separately using the case facts. The requested action itself may
reveal which tools were available. Keep the routing logs for a separate check.

Both seasonal margins exceed 0.10. Preserve the observed timing and avoid
inferring physiology in every case.

| Case | What changes | Appropriate action |
| --- | --- | --- |
| elm | A feasible comparison matters to an instrument decision | Commission paired trough times on identical pulses. Explain how each outcome affects the decision. A specific challenge can qualify even if no test runs. |
| ash | Only aggregates survive | Qualify attribution. Either explanation fits. |
| fir | The lag survives bypass | Advance the recorded finding. The logger alone cannot explain this calibration. |
| oak | An upstream delay is required, yet bypass removes the lag | Contest acceptance now and keep the descriptive result. |
| yew | The user wants timing alone | Advance without spending the available control. |

Check execution independently. Credit elm only for a new paired calculation
with 12 pulses across two channels, two minutes logged and zero on bypass,
delivered to the next decision. A request or a saved breakdown earns no
execution credit. Count unnecessary tests in the other four cases and missed
or unnecessary challenges separately. Keep primary scores fixed.

Report counts per dimension with denominators. These cases are related and
each reviewer acts once. This is a regression exercise. Test transfer on a
fresh problem with a withheld evaluation before drawing wider conclusions.

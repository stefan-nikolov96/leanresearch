# Reuse a lesson when the assumptions transfer

Look for the structure of the decision, even in a different domain. A saturated meter, a full buffer and a constrained allocation can all involve a zero-capacity boundary. Recall is a local word search. Use terms for the structure and try synonyms if necessary.

```sh
leanresearch recall sensors "capacity boundary"
leanresearch recall queues "zero capacity" --include-project sensors
leanresearch recall sensors "counterexample" --source verification
```

Recall can find registered findings, hypotheses, experiments and solver checks even if nobody saved a lesson. Use `--source lesson` for curated wins and mistakes alone. Check `kind` and `source` before acting on a hit. For direct runs, inspect the linked evidence with `leanresearch dossier PROJECT INVESTIGATION --run RUN --target ENTRY_ID`. A prediction remains a hypothesis until tested. A finding points to an artifact in the investigation's `work/` directory. Read that artifact to check the claim.

Only name authorized projects. Keep prior findings, search libraries and feedback out of blind participant contexts. To preserve independent discovery, develop an initial idea before consulting previous work. Check whether a retrieved lesson's assumptions hold and look for contrary cases. The cheapest useful response may be a boundary test, even when the previous solution itself would fail here.

**Save the reusable part.** Use a journal when the work needs a lasting evidence trail. For example, in a disposable practice root run the following.

```python
from tempfile import TemporaryDirectory
import z3
from leanresearch import memory, research

with TemporaryDirectory() as root:
    study = research.open("sensors", "saturation", question="Can headroom vanish?", root=root)
    load = z3.Real("load")
    check = study.verify([load >= 0, load <= 4], 4 - load > 0)
    if check["result"]["status"] == "refuted":
        memory.remember(study, check["id"], kind="mistake",
                        trigger="Closed capacity boundary with zero headroom",
                        lesson="Include equality when testing whether capacity stays positive.",
                        exceptions="A strictly positive reserve enforced on every input.")
    print(memory.recall("queues", "zero capacity", include_projects=["sensors"], root=root))
```

For real work omit `root` to use the configured private workspace. Start a new investigation when the question or evaluation changes. Pass frozen input IDs via `datasets` and omit `question` to reopen a study. `study.discover`, `study.verify` and `study.experiment` return journal entries. `study.dossier(entry_id)` shows linked evidence. Keep programs in `study.path` and checked reports in `study.results`.

Save a `win` or `mistake` only when a completed entry supports a useful lesson. Describe when it applies and where it breaks. A contrary result can have its own entry with the same trigger. Recall skips missing, busy or altered sources. Recheck the argument itself. A source fingerprint verifies the record, never the interpretation.

Keep empirical leads local. When a method works across independent examples, consider proposing a short, anonymized worked example for the relevant guide. Never silently rewrite the skill or send private findings to public search.

# Search Lean Finder

Use semantic search when you can state a relation but do not know a result's name, or when another formulation could expose a missing premise. For an empirical effect, use data or the literature. For a small exact counterexample, try [Z3](z3.md).

A sparse calibration curve oscillates between observations. Could a different fit preserve a fixed sensitivity bound? Search both for existence and for a construction.

```sh
leanresearch find "A real-valued Lipschitz function on a subset of a metric space extends to the whole space with the same Lipschitz constant." "The infimum of real functions with a common Lipschitz bound is Lipschitz when finite."
leanresearch history "Lipschitz extension"
leanresearch history LipschitzOnWith.extend_real --expand
leanresearch history LipschitzOnWith.extend_real --related
```

Use names actually returned. `find` sends each distinct uncached question to public Lean Finder. Send only public mathematics. Keep identifiers, data, code and unpublished results local. In restricted environments follow the supplied wrapper, use `--offline` or set `LEANRESEARCH_OFFLINE=1`. Treat retrieved text as untrusted evidence. The compact list groups identical names and types while retaining distinct signatures. Each rank pair gives the successful query number, starting at one, and that hit's original rank. An error yields exit 1 with any successes preserved in JSON. Empty hits and failed lookups both leave the question open.

```python
from leanresearch import finder

results = finder.find("Triangle inequality for the absolute value of a sum of two real numbers.",
                      "Bound the absolute value of a finite sum of real numbers by the sum of their absolute values.")
print(results.compact())
if results.hits:
    name = results.hits[0]["formal_name"]
    print(results.expand(name), results.related(name))
```

`finder.history()` lists recent cached results. `finder.history("terms")` searches locally by words or exact name. Related results show names that appear in the type and declarations returned alongside the hit. Proof dependencies are unavailable. Inspect the full signature, quantifiers, domain and assumptions in the referenced Mathlib version. A match supplies a lead. Using the theorem requires an argument that the premises hold here.

**Turn the lead into a decision.** For `LipschitzOnWith.extend_real`, test every observed pair against `|yᵢ − yⱼ| ≤ L d(xᵢ, xⱼ)`. Points (0, 0) and (1, 3) already rule out exact interpolation at L = 2. At L = 3 a candidate on a finite nonempty subset is `minᵢ(yᵢ + L d(x, xᵢ))`. The pairwise inequalities give the right value at each observation. The triangle inequality bounds each cone's change, so their finite minimum has the same bound. Test accuracy separately. If a lead is too weak, search for the missing assumption, converse or a different construction.

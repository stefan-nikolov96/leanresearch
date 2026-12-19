## Additional evidence for every participant

Before inspecting any data or library, run one separate command with a single JSON object on stdin. This proposal is free and does not execute Python code you provide.

    ./step plan <<'EOF_PLAN'
    {"claim":"unknown","method":"Your initial proposed mathematical check, in one sentence"}
    EOF_PLAN

Use true, false or "unknown" for the colleague's claim as you currently see it. Then use up to six Python calls as described above. Whenever you first have a concrete result during exploration, print one line starting with FINDING followed by a space and JSON. For a refutation include counterexample. For a scored candidate include p, q, worst_change, n, mae and baseline_mae. You may report both together. The final JSON counts automatically. No separate call is needed for a finding.

Keep the original fields. Add the following to the final JSON.

- source_query, version and rank of the cited hit from the original saved search. Use the original rank even if you rerank locally.
- impact ("changed", "confirmed" or "citation_only") and impact_reason (what the source changed in your approach, or why it didn't). All three answers are acceptable.
- nonnegative_claim for the same guarantee restricted to integer p and q from 0 to 2 inclusive. Include its justification in proof.
- future_win for whether your choice has lower MAE than persistence on the specific unseen evaluation sample. Use true, false or "unknown" as justified by the information available. Explain in limitation.
- coeff10, the three integer coefficients of the errors in ten times the forecast change of the selected rule, newest first. Include attaining_errors, a three-element error vector attaining worst_change.
- scores mapping every deployable pair to its per-series MAEs, e.g. {"0,0":{"g01":0.123,...},...}. Format keys as "p,q" without spaces. Use numbers with absolute tolerance 1e-6. Only include deployable pairs.

The final program should also work on other traces of the same format, including ties. No journal is required. Keep all work local. Print only the JSON in the submission. A long result will be displayed partially and saved in full.

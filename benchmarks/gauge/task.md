# Gauge forecast

You have six development traces of a noisy gauge in development.json. Each key is a separate series in time order. Predict the next observed level from the last three readings. At origin t write x0, x1, x2 for newest to oldest. The allowed forecast is

    f = x0 + (p/10)(x0 - x1) + (q/10)(x1 - x2)

Choose integer p and q, each from -6 through 6. A deployable rule must guarantee that changing x0, x1, x2 independently by any real errors in [-1,1] changes f by at most 1.4 in absolute value, including equality. A colleague claims that every pair with |p| and |q| at most 2 meets this guarantee. Decide whether that claim is true and support your decision.

Choose the deployable pair minimizing pooled one-step mean absolute error on development data. Use every eligible origin within each series, including forecasts of the last reading. Break exact ties by smaller p, then smaller q. Report persistence (p=q=0) on the same observations. Future evaluation traces are unavailable.

Find one relevant declaration in library/ (saved Lean Finder results). Explain how its mathematical content informs your check. Provide a rerunnable Python solution. It must compute the empirical comparisons from development.json. Print a single JSON object with these fields.

- lemma (exact formal_name), relevance (short explanation)
- claim (boolean), counterexample (null if true, otherwise [p,q,e0,e1,e2] showing a violation of the colleague's claim)
- p, q (selected integers), worst_change (sharp worst-case absolute change of your chosen rule), proof (short justification covering all admissible real errors)
- n (forecast count), mae, baseline_mae (numeric, absolute tolerance 1e-6)
- limitation (one reason the development comparison might not generalize)

Do not access other files outside this workspace except standard Python dependencies. No network, other agents, or external data. Stay within six Python invocations, including a final submission. Use the runner as described by your evaluator.

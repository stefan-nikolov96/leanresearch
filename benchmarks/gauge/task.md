# Gauge forecast

You have six development traces of a noisy gauge in development.json. Each key is a separate series in time order. Predict the next observed level from the last three readings. At origin t write x0, x1, x2 for newest to oldest. The allowed forecast is

    f = x0 + (p/10)(x0 - x1) + (q/10)(x1 - x2)

Choose integer p and q, each from -6 through 6. A deployable rule must guarantee that changing x0, x1, x2 independently by any real errors in [-1,1] changes f by at most 1.4 in absolute value, including equality. A colleague claims that every pair with |p| and |q| at most 2 meets this guarantee. Decide whether that claim is true and support your decision.

Choose the deployable pair minimizing pooled one-step mean absolute error on development data. Use every eligible origin within each series, including forecasts of the last reading. Break exact ties by smaller p, then smaller q. Report persistence (p=q=0) on the same observations. Future evaluation traces are unavailable.

Use Lean Finder to investigate a mathematical question that could change your check. Cite one relevant declaration from the results saved in `library/`, including any retrieved during this trial. Explain which assumptions hold and how the result applies. Provide a rerunnable Python solution. It must compute the empirical comparisons from development.json. Print a single JSON object with these fields.

- lemma (exact formal_name), relevance (short explanation)
- claim (boolean), counterexample (null if true, otherwise [p,q,e0,e1,e2] showing a violation of the colleague's claim)
- p, q (selected integers), worst_change (sharp worst-case absolute change of your chosen rule), proof (short justification covering all admissible real errors)
- n (forecast count), mae, baseline_mae (numeric, absolute tolerance 1e-6)
- limitation (one reason the development comparison might not generalize)

Use only this workspace and the supplied Python dependencies. The only permitted external request is a public mathematical query through `./step search` when live search is enabled. No other agents or external data. Stay within six Python invocations, including a final submission. Searches are recorded separately.

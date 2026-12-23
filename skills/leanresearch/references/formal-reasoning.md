# What exactly would be proved?

A formal check is useful when one counterexample could eliminate a design, a cheaper surrogate could replace a calculation or two implementations ought to agree. Use an experiment for a claim about typical performance on unseen data.

**Information matters.** A controller must choose one action before the outcome is known. “For each outcome there is a feasible action” allows the action to depend on the future. “There is one action feasible in every outcome” captures the decision requirement. With outcomes 0 and 1 and success defined as matching the outcome, the first is true and the second is false. Use one shared variable across scenarios to encode the second. For a finite list this needs only a conjunction.

**Check the bridge to the implementation.** Include endpoints, ties, empty inputs and inactive branches if the task admits them. Specify units, the time of each observation and the rounding rule. A proof about real numbers need not hold for a rounded implementation. Test the actual function against an independent tiny enumeration, including every branch that could change the decision.

For example, the intended delivery is the smaller of a nonnegative request and remaining capacity. A shortcut that applies the cap only when capacity is positive silently returns the full request at capacity zero. A proof that assumes strictly positive capacity would miss the error. A [Z3 comparison](z3.md) on the closed domain finds the omitted case. Turn the witness into an executable regression test.

If the proof would need assumptions the task cannot support, narrow the guarantee or keep the question open. A retrieved declaration, a solver check on an encoding and a Lean-checked proof of a formal statement provide different evidence. Say which one you have.

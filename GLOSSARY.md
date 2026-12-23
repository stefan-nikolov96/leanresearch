# Research projects

A researcher can revisit the same subject through several questions. The [workflow vocabulary](CONTEXT.md) describes decisions within an investigation.

## Project

An ongoing body of research that groups related **problems**, **investigations** and **dataset snapshots**.

## Problem

The outcome a researcher wants, the constraints a solution must respect and the rule for accepting it. An empirical problem also names the metric and baseline. A mathematical problem can ask for a proof or computation. Several **investigations** can study the same problem.

## Dataset snapshot

An identifiable set of inputs or a manifest describing a specific selection of inputs. One snapshot can support several **investigations**. A change to the sample or split defines another snapshot.

## Investigation

One question under stated evaluation conditions. An investigation can compare multiple **runs**, draw on several **dataset snapshots**, or synthesize earlier work. It may end with **findings** alone.

## Research handoff

An ordered set of tested directions for a developer. Each includes the evidence from a reviewed **experiment** and the next test worth running. The order reflects research promise. Independent evaluation of the final implementation remains open.

## Solution proposal

The approach a reviewed **run** recommends for supervised implementation after independent confirmation. It connects the **problem** to a representation, the conditions under which it was tested, the supporting **experiment**, proof or computation and the limits of the claim.

## Run

One execution of a research approach within an **investigation**. A matched comparison has separate runs for its participants. Resuming a run continues the same attempt.

## Experiment

A test of a proposal within a **run**. The same program can be tested more than once. A replay checks a recorded execution and adds no independent evidence.

## Artifact

An output or supporting record of an **investigation**, such as a score table, model, notebook or review.

## Finding

A scoped observation, result, hypothesis or open question grounded in a specific **artifact**. Findings can describe individual **runs** or comparisons across them.

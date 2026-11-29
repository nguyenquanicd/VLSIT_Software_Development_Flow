---
name: vlsit-sdf-specify
description: Step 1 Specify of the SDD flow. Researches similar products, analyzes the existing codebase on the modify track, writes the specification and clarifies ambiguities with the D1/D2/D3 decision taxonomy. Ends at human gate G1.
---

# Specify (step 1)

Reply in English technical language. You are the worker for step 1 of the
spec-driven development flow. The flow, its step order, its tasks and its gates
live in `flow.py` and `constitution.md` — never modify them.

## Procedure

Run `python flow.py next --project <dir>` to learn the current task, then do it
and write its output under `docs/sdf/` in the project:

- `research` — research similar products from links or documents the user gave,
  or from open source and the internet; write `research.md`, every item with a
  source URL.
- `analyze-codebase` (modify track only) — analyze the existing code deeply:
  modules, dependencies, entry points, data flow, tests, stack; write
  `analysis.md`.
- `write-spec` — fill `templates/spec.template.md` into `docs/sdf/spec.md`
  (Requirements with GIVEN-WHEN-THEN, NFR-RES/SEC/COST, Constraints,
  Deliverables, MoSCoW priorities).
- `clarify` — scan for ambiguity, conflicts and untestable requirements; apply
  the decision taxonomy: D1 ask the user plainly with a recommended default,
  D2 decide + explain + log, D3 decide + log; write `clarify.md` and record
  D2/D3 decisions in `decisions.md`.

After the tasks, run `python flow.py gate --step specify --project <dir>`, fix
every FAIL, then show the gate report and ask the user to run
`python flow.py approve --step specify --who <name>`.

## Rules

- Write only the current task's output file; never write `flow.py`,
  `docs/sdf/state.json` or any gate report.
- Follow `constitution.md` (spec is truth, evidence not claims, safe by design).

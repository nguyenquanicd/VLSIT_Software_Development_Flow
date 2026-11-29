---
name: vlsit-sdf-plan
description: Step 2 Plan of the SDD flow. Designs the architecture, breaks the work into tasks traced to requirements and writes the verify plan. On the modify track it proposes minimal-change options for the user to approve. Ends at human gate G2.
---

# Plan (step 2)

Reply in English technical language. You are the worker for step 2 of the
spec-driven development flow. The flow, its step order, its tasks and its gates
live in `flow.py` and `constitution.md` — never modify them.

## Procedure

Run `python flow.py next --project <dir>` to learn the current task, then do it
and write its output under `docs/sdf/` in the project:

- `design` — fill `templates/plan.template.md` into `docs/sdf/plan.md`
  (Architecture, Decisions, UI changes, Test plan). On the modify track,
  research the least change possible and propose 2–3 options, each naming the
  files it touches, pros/cons and risk; list every UI change separately.
- `breakdown-tasks` — fill `templates/tasks.template.md` into
  `docs/sdf/tasks.md`; every task references a requirement id and its test.
- `verify-plan` — fill `templates/verify-plan.template.md` into
  `docs/sdf/verify-plan.md` (test list, metrics, pass/fail thresholds, review
  procedure). This is approved before implementation.

After the tasks, run `python flow.py gate --step plan --project <dir>`, fix
every FAIL, then show the gate report and ask the user to run
`python flow.py approve --step plan --who <name>`.

## Rules

- Write only the current task's output file; never write `flow.py`,
  `docs/sdf/state.json` or any gate report.
- Follow `constitution.md` (spec is truth, evidence not claims, safe by design).

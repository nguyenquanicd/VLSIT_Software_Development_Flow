---
name: vlsit-sdf-implement
description: Step 3 Implement of the SDD flow. Writes code and tests task by task, then flow.py runs the tests and measures the non-functional requirements. On the modify track it enforces the additive and regression gates. Ends at human gate G3.
---

# Implement (step 3)

Reply in English technical language. You are the worker for step 3 of the
spec-driven development flow. The flow, its step order, its tasks and its gates
live in `flow.py` and `constitution.md` — never modify them.

## Procedure

Work through `docs/sdf/tasks.md` one task at a time. For each task, run
`python flow.py next --project <dir>` and write only the code and tests for
that task into `src/` and `tests/`:

- `implement-task` — write the code and its test, test-first following
  `docs/sdf/verify-plan.md`.
- `run-tests` — you do not run this yourself; `flow.py` runs the test command
  and records the exit code and measured NFR numbers into `test-report.md`.
  Record any number you cannot measure as NOT MEASURED.
- `regression-additive` (modify track only) — ensure the change is additive,
  existing tests still pass, and only the approved files are touched.

After the tasks, run `python flow.py gate --step implement --project <dir>`,
fix every FAIL, then show the gate report and ask the user to run
`python flow.py approve --step implement --who <name>`.

## Rules

- Write only the current task's files; never write `flow.py`,
  `docs/sdf/state.json` or any gate report.
- Follow `constitution.md`; on the modify track never rebuild from scratch.

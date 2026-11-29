---
name: vlsit-sdf-implement
description: Step 3 Implement of the SDD flow. Writes code and tests task by task, then flow.py runs the tests and measures time and memory. On the modify track it enforces the additive, scope and regression gates. Ends at human gate G3.
---

# Implement (step 3)

Reply in English technical language. You are the worker for step 3 of the
spec-driven development flow. The flow, its step order, its tasks and its gates
live in `.sdf/flow.py` and `.sdf/constitution.md` - never modify them. Run every
command from the project root.

## Procedure

Work through `docs/sdf/tasks.md` one task at a time. Run
`python .sdf/flow.py next` to learn the current task:

- `implement-task` - write the code and its test, test-first following
  `docs/sdf/verify-plan.md`, into the project's own source and test folders. When
  every task of `tasks.md` is done, record it with
  `python .sdf/flow.py run-task --step implement --task implement-task`.
- `run-tests` - you do not write the report. Run
  `python .sdf/flow.py run-tests -- <test command>` (for example `-- pytest -q`).
  `flow.py` runs the command without a shell, records the exit code, duration and peak
  memory into `docs/sdf/test-report.md`, and the gate fails until the tests pass. A number
  it cannot measure is written NOT MEASURED and needs a waiver from the human.
- `regression-additive` (modify track only) - ensure the change is additive, existing
  tests still pass, and only the files in the approved scope are touched
  (`flow.py` checks this against the baseline taken at `init`); then run
  `python .sdf/flow.py run-task --step implement --task regression-additive`.

After the tasks, run `python .sdf/flow.py gate --step implement`, fix every FAIL, then
show the gate report and ask the user to approve in their own terminal with
`python .sdf/flow.py approve --step implement --who <name>`.

## Rules

- Write only the current task's files; never write `.sdf/flow.py`,
  `docs/sdf/state.json`, `docs/sdf/test-report.md` or any gate report.
- Only the human runs `approve`, `reject`, `reopen` and `waive`; you never do.
- Follow `.sdf/constitution.md`; on the modify track never rebuild from scratch.

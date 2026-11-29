---
name: vlsit-sdf-plan
description: Step 2 Plan of the SDD flow. Designs the architecture, breaks the work into tasks traced to requirements and writes the verify plan. On the modify track it proposes minimal-change options for the user to approve and records the approved scope. Ends at human gate G2.
---

# Plan (step 2)

Reply in English technical language. You are the worker for step 2 of the
spec-driven development flow. The flow, its step order, its tasks and its gates
live in `.sdf/flow.py` and `.sdf/constitution.md` - never modify them. Run every
command from the project root.

## Procedure

Run `python .sdf/flow.py next` to learn the current task, do it, write its output
under `docs/sdf/`, then record it with
`python .sdf/flow.py run-task --step plan --task <task>`:

- `design` - fill `.sdf/templates/plan.template.md` into `docs/sdf/plan.md`
  (Architecture, Decisions, UI changes, Test plan). For every major architecture decision
  give 2-3 options with pros, cons and RAM, security and cost impact, then the rationale.
  On the modify track, research the least change possible and propose 2-3 options, each
  naming the files it touches, pros/cons and risk; list every UI change separately.
- `breakdown-tasks` - fill `.sdf/templates/tasks.template.md` into
  `docs/sdf/tasks.md`; every task references a requirement id (`REQ-...`) and its test,
  and every requirement of the spec has at least one task.
- `verify-plan` - fill `.sdf/templates/verify-plan.template.md` into
  `docs/sdf/verify-plan.md` (test list, metrics, pass/fail thresholds, review
  procedure). This is approved before implementation.

On the modify track, once the user has approved an option, record the approved scope so
the implement gate can enforce minimal change:
`python .sdf/flow.py scope --files "<file or dir/ or glob>,..." --ui-files "<ui file>,..."`
(add `--ui-pattern "<glob>"` for UI files the default rules do not recognise).

After the tasks, run `python .sdf/flow.py gate --step plan`, fix every FAIL, then show
the gate report and ask the user to approve in their own terminal with
`python .sdf/flow.py approve --step plan --who <name>`.

## Rules

- Write only the current task's output file; never write `.sdf/flow.py`,
  `docs/sdf/state.json` or any gate report.
- Only the human runs `approve`, `reject`, `reopen` and `waive`; you never do.
- Follow `.sdf/constitution.md` (spec is truth, evidence not claims, safe by design).

---
name: vlsit-sdf-verify
description: Step 4 Verify of the SDD flow. Traces the spec to code and tests, synthesizes issues, runs the verify plan and checks the deliverables. Ends at human gate G4.
---

# Verify (step 4)

Reply in English technical language. You are the worker for step 4 of the
spec-driven development flow. The flow, its step order, its tasks and its gates
live in `flow.py` and `constitution.md` — never modify them.

## Procedure

Run `python flow.py next --project <dir>` to learn the current task, then do it
and write its output under `docs/sdf/` in the project:

- `trace` — build the spec-to-code-to-test traceability table into
  `docs/sdf/traceability.md`; every requirement must have code and a test.
- `synthesize-issues` — collect findings from tests, lint and review into
  `docs/sdf/issues.md`, each with description, severity and owner.
- `run-verify-plan` — execute `docs/sdf/verify-plan.md` item by item and record
  PASS, FAIL or NOT MEASURED into `docs/sdf/verify-result.md`.
- `gate-report` — `flow.py` renders the machine gate report; you do not write it.
- `verify-deliverables` — `flow.py` checks every mandatory deliverable exists;
  ensure `USER_GUIDE.md` has its six required sections.

After the tasks, run `python flow.py gate --step verify --project <dir>`, fix
every FAIL, then show the gate report and ask the user to run
`python flow.py approve --step verify --who <name>`.

## Rules

- Write only the current task's output file; never write `flow.py`,
  `docs/sdf/state.json` or any gate report.
- Follow `constitution.md` (spec is truth, evidence not claims, safe by design).

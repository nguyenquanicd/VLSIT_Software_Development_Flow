---
name: vlsit-sdf-verify
description: Step 4 Verify of the SDD flow. Traces the spec to code and tests, synthesizes issues, reviews independently, runs the verify plan, scans for secrets and vulnerable dependencies and checks the deliverables. Ends at human gate G4.
---

# Verify (step 4)

Reply in English technical language. You are the worker for step 4 of the
spec-driven development flow. The flow, its step order, its tasks and its gates
live in `.sdf/flow.py` and `.sdf/constitution.md` - never modify them. Run every
command from the project root.

## Procedure

Run `python .sdf/flow.py next` to learn the current task, do it, write its output under
`docs/sdf/`, then record it with `python .sdf/flow.py run-task --step verify --task <task>`:

- `trace` - build the spec-to-code-to-test traceability table into
  `docs/sdf/traceability.md`; every requirement id (`REQ-...`) of the spec must appear
  with its code and its test.
- `synthesize-issues` - collect findings from tests, lint and review into
  `docs/sdf/issues.md`, each with description, severity and owner.
- `review` - review the change independently of how it was written (correctness, security,
  cost, maintainability, fit with the spec) into `docs/sdf/review.md`.
- `run-verify-plan` - execute `docs/sdf/verify-plan.md` item by item and record PASS,
  FAIL or NOT MEASURED into `docs/sdf/verify-result.md`.
- `security-scan` - you do not write it. Run `python .sdf/flow.py security-scan`:
  `flow.py` scans the working tree for secrets (redacted) and audits dependency
  manifests with the native tools, writes `docs/sdf/security-scan.md`, and the gate fails
  on findings or on audits that could not run. Never paste a secret into chat.
- `gate-report` and `verify-deliverables` - `flow.py` renders the report and checks every
  mandatory deliverable when you run the gate; you do not write them. Make sure
  `USER_GUIDE.md` has its six required sections, each filled in, and `README.md` exists.

After the tasks, run `python .sdf/flow.py gate --step verify`, fix every FAIL, then show
the gate report and ask the user to approve in their own terminal with
`python .sdf/flow.py approve --step verify --who <name>`. If a legitimate item cannot be
measured or fixed, tell the user; only the human can waive it with
`python .sdf/flow.py waive`.

## Rules

- Write only the current task's output file; never write `.sdf/flow.py`,
  `docs/sdf/state.json` or any gate report.
- Only the human runs `approve`, `reject`, `reopen` and `waive`; you never do.
- Follow `.sdf/constitution.md` (spec is truth, evidence not claims, safe by design).

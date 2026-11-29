---
name: vlsit-sdf-specify
description: Step 1 Specify of the SDD flow. Researches similar products, analyzes the existing codebase on the modify track, writes the specification and clarifies ambiguities with the D1/D2/D3 decision taxonomy. Ends at human gate G1.
---

# Specify (step 1)

Reply in English technical language. You are the worker for step 1 of the
spec-driven development flow. The flow, its step order, its tasks and its gates
live in `.sdf/flow.py` and `.sdf/constitution.md` - never modify them. Run every
command from the project root.

## Procedure

Run `python .sdf/flow.py next` to learn the current task, do it, write its output
under `docs/sdf/`, then record it with
`python .sdf/flow.py run-task --step specify --task <task>`:

- `research` - research similar products from links or documents the user gave,
  or from open source and the internet; write `docs/sdf/research.md`, every item
  with a source URL.
- `analyze-codebase` (modify track only) - analyze the existing code deeply:
  modules, dependencies, entry points, data flow, tests, stack; write
  `docs/sdf/analysis.md`.
- `write-spec` - fill `.sdf/templates/spec.template.md` into `docs/sdf/spec.md`.
  Give every requirement an id (`REQ-001`, `REQ-002`, ...) with GIVEN-WHEN-THEN
  acceptance criteria; later steps trace each id to a task, code and a test. Add at
  least one `NFR-RES`, one `NFR-SEC` and one `NFR-COST` requirement, constraints,
  deliverables and MoSCoW priorities.
- `clarify` - scan for ambiguity, conflicts and untestable requirements and write
  `docs/sdf/clarify.md`. Apply the decision taxonomy: D1 ask the user plainly with a
  recommended default; D2 decide, explain and log; D3 decide and log. Log each decision
  with `python .sdf/flow.py decide --level D2 --title "<title>" --why "<reason>"`
  (a D1 decision also needs `--who <user>`). `flow.py` writes `docs/sdf/decisions.md`;
  never write that file yourself.

After the tasks, run `python .sdf/flow.py gate --step specify`, fix every FAIL, then
show the gate report and ask the user to approve in their own terminal with
`python .sdf/flow.py approve --step specify --who <name>`.

## Rules

- Write only the current task's output file; never write `.sdf/flow.py`,
  `docs/sdf/state.json`, `docs/sdf/decisions.md` or any gate report.
- Only the human runs `approve`, `reject`, `reopen` and `waive`; you never do.
- Follow `.sdf/constitution.md` (spec is truth, evidence not claims, safe by design).

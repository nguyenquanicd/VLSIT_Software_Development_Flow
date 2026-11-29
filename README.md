# VLSIT Software Development Flow — SDD

> **Spec-Driven Development flow with a fixed Python orchestrator, four step skills, and four human gates.**
> **Quy trình Spec-Driven Development với orchestrator Python cố định, bốn skill theo bước và bốn cổng duyệt.**

Build software with an AI agent (Claude Code / Codex / DeepSeek Harness) where **you** decide the
flow, the flow lives in one fixed Python file the LLM cannot edit, and a human approves every
step against a machine-generated gate report.

Xây phần mềm cùng agent AI (Claude Code / Codex / DeepSeek Harness) trong đó **bạn** quyết định quy
trình, quy trình nằm trong một file Python cố định mà LLM không được sửa, và người duyệt từng
bước dựa trên gate report do máy sinh ra.

**Author / Tác giả:** Nguyễn Quân — GitHub [@nguyenquanicd](https://github.com/nguyenquanicd) — Apache License 2.0.

## How it works / Cách hoạt động

```
Workflow  (flow.py — fixed, LLM cannot edit / cố định, LLM không sửa)
  Step 1 Specify ──G1──> Step 2 Plan ──G2──> Step 3 Implement ──G3──> Step 4 Verify ──G4──> Done
```

Three levels / Ba tầng:

- **Workflow** — a step orchestrator running four fixed steps in order.
- **Step** — a task orchestrator running the step's tasks, each task = one LLM call → one output file.
- **Gate** — machine gates (Entry/Draft/Evidence) verify real evidence; four **human gates** stop for approval.

| Step / Bước | Skill | Output / Kết quả | Gate |
|---|---|---|---|
| Specify | `vlsit-sdf-specify` | `spec.md` (research + analysis + clarify) | G1 |
| Plan | `vlsit-sdf-plan` | `plan.md`, `tasks.md`, `verify-plan.md` | G2 |
| Implement | `vlsit-sdf-implement` | code + `test-report.md` (tests run by machine) | G3 |
| Verify | `vlsit-sdf-verify` | `gate-report.md`, `issues.md`, traceability | G4 |

## Two tracks / Hai luồng

`flow.py` auto-detects the track / `flow.py` tự phát hiện luồng:

- **build-new** — an empty project is built from scratch.
- **modify** — an existing codebase is analysed deeply, a minimal change is proposed as 2–3
  options for you to approve, and the flow **never rebuilds from scratch** (additive diff +
  regression enforced by a gate).

## Deliverables / Bàn giao

You always know what you receive and where it is stored / Bạn luôn biết mình nhận gì và lưu ở đâu:

- **`USER_GUIDE.md`** (mandatory, one file) — description, installation, usage, configuration,
  FAQ/troubleshooting, uninstall.
- **Source code + tests**, **`README.md`** — mandatory.
- `CHANGELOG.md`, `LICENSE`, installer, DB schema, API docs — optional.
- `docs/sdf/*` — the internal workflow record (spec, plan, gate reports), for audit.

## Quick start / Bắt đầu nhanh

```bash
# install the four skills into a project or your user folders
powershell -NoProfile -ExecutionPolicy Bypass -File .\tools\install.ps1 -Target <project-dir>

# then, in the project, start or drive the flow
python flow.py init --project <dir>
python flow.py next
python flow.py gate --step specify
python flow.py approve --step specify --who <your-name>
python flow.py status
```

## Files / Cấu trúc

```
flow.py            fixed orchestrator (steps, tasks, gates, reports) — LLM must not edit
constitution.md    invariant rules + decision taxonomy (D1/D2/D3)
templates/         prompt/artifact templates (spec, plan, tasks, verify-plan, USER_GUIDE, deliverables)
.claude/skills/    4 step skills (Claude Code)
.agents/skills/    the same 4 skills (Codex)
.dsh/skills/       the same 4 skills (DeepSeek Harness)
legacy/            the previous nine-skill flow, archived for reference
tools/             install, sync and verify scripts
```

## License / Giấy phép

Apache License 2.0. See / xem `LICENSE` và `NOTICE`.

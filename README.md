# VLSIT Software Development Flow — SDD

> **Spec-Driven Development flow with a fixed Python orchestrator, four step skills, and four human gates.**
> **Quy trình Spec-Driven Development với orchestrator Python cố định, bốn skill theo bước và bốn cổng duyệt.**

Build software with an AI agent (Claude Code / Codex / DeepSeek Harness) where **you** decide the
flow, the flow lives in one fixed Python file the LLM cannot edit, and a human approves every
step against a machine-generated gate report. Runs on **Windows, Linux and macOS** with the Python
standard library only.

Xây phần mềm cùng agent AI (Claude Code / Codex / DeepSeek Harness) trong đó **bạn** quyết định quy
trình, quy trình nằm trong một file Python cố định mà LLM không được sửa, và người duyệt từng
bước dựa trên gate report do máy sinh ra. Chạy trên **Windows, Linux và macOS**, chỉ cần thư viện
chuẩn của Python.

**Author / Tác giả:** Nguyễn Quân — GitHub [@nguyenquanicd](https://github.com/nguyenquanicd) — Apache License 2.0.

## How it works / Cách hoạt động

```
Workflow  (flow.py — fixed, LLM cannot edit / cố định, LLM không sửa)
  Step 1 Specify ──G1──> Step 2 Plan ──G2──> Step 3 Implement ──G3──> Step 4 Verify ──G4──> Done
```

Three levels / Ba tầng:

- **Workflow** — a step orchestrator running four fixed steps in order.
- **Step** — a task orchestrator running the step's tasks, each task = one LLM call → one output file.
- **Gate** — machine gates (Entry, Tasks, Draft, Evidence, Security) verify real evidence; four
  **human gates** stop for approval. `approve` runs the machine gate first and refuses on any FAIL.

| Step / Bước | Skill | Output / Kết quả | Gate |
|---|---|---|---|
| Specify | `vlsit-sdf-specify` | `research.md`, `spec.md` (requirements `REQ-...`), `clarify.md`, `decisions.md` | G1 |
| Plan | `vlsit-sdf-plan` | `plan.md`, `tasks.md`, `verify-plan.md` (+ approved scope on the modify track) | G2 |
| Implement | `vlsit-sdf-implement` | code + `test-report.md` (tests run and measured by `flow.py`) | G3 |
| Verify | `vlsit-sdf-verify` | `traceability.md`, `issues.md`, `review.md`, `verify-result.md`, `security-scan.md` | G4 |

Gate reports are written to `docs/sdf/gate-reports/G1.md` … `G4.md`.

## Two tracks / Hai luồng

`flow.py init` auto-detects the track / `flow.py init` tự phát hiện luồng:

- **build-new** — a project with only documentation, licence and VCS files is built from scratch.
- **modify** — a project that already holds files of its own (any language) is analysed deeply,
  a minimal change is proposed as 2–3 options for you to approve, and the flow **never rebuilds
  from scratch**: `init` takes a baseline snapshot, and the Implement gate fails on any added,
  modified or deleted file outside the approved scope and on any UI file not approved.

## Install / Cài đặt

Requires Python 3.9+ (tested on 3.12; CI runs 3.9 and 3.12 on all three systems).

```bash
# 1. install the skills and the flow (.sdf/) into a project
python tools/install.py --target <project-dir>

# or install the skills for your user, then add the flow to each project
python tools/install.py --user
python tools/install.py --target <project-dir> --flow-only
```

The installer puts the four skills into `.claude/skills`, `.agents/skills` and `.dsh/skills` of the
project, and the flow (`flow.py`, `sdf_scan.py`, `constitution.md`, `templates/`) into `.sdf/`.
Use `--tool claude|codex|dsh` to limit the agents and `--force` to replace what exists.

## Quick start / Bắt đầu nhanh

Run these from the project root (`--project` defaults to the current directory):

```bash
python .sdf/flow.py init
python .sdf/flow.py next
python .sdf/flow.py gate --step specify
python .sdf/flow.py approve --step specify --who <your-name>
python .sdf/flow.py status
```

The agent runs `next`, `run-task` and `gate`; **you** run `approve`, `reject`, `reopen` and `waive`.
`approve` asks you to type the step name; `--non-interactive` exists for scripted runs and is
recorded in the gate report.

### Commands / Lệnh

| Command | Purpose |
|---|---|
| `init [--mode build-new\|modify] [--force]` | create the flow; refuses to overwrite without `--force` |
| `status`, `next` | where you are, and the next task |
| `run-task --step S --task T` | record a finished task (validated step, name and order) |
| `run-tests -- <command>` | run the tests, record exit code, duration, peak memory |
| `security-scan` | secret scan and dependency audit (Verify) |
| `scope --files ... --ui-files ...` | record the approved modify scope (Plan) |
| `decide --level D1\|D2\|D3 --title ... --why ...` | log a decision into `decisions.md` |
| `gate --step S` | run the machine gates; exit code 1 on FAIL |
| `approve --step S --who NAME` | human approval (runs the gate first) |
| `reject --step S --reason ... [--redo t1,t2]` | human rejection |
| `reopen --step S --reason ... --who NAME` | change control: reopen a step and every later step |
| `waive --step S --item ITEM --reason ... --who NAME` | human waiver of NOT MEASURED, `tests`, `secrets` or `deps` |

Exit codes: `0` success, `1` a check failed (gate FAIL, approval refused, scan findings), `2` usage
or state error.

## Deliverables / Bàn giao

You always know what you receive and where it is stored / Bạn luôn biết mình nhận gì và lưu ở đâu:

- **`USER_GUIDE.md`** (mandatory, one file) — description, installation, usage, configuration,
  FAQ/troubleshooting, uninstall. All six sections must be filled in.
- **Source code + tests**, **`README.md`** — mandatory.
- `CHANGELOG.md`, `LICENSE`, installer, DB schema, API docs — optional.
- `docs/sdf/*` — the internal workflow record (spec, plan, gate reports, decisions), for audit.

## Scope / Phạm vi

The flow covers specify → plan → implement → verify, including a secret scan and a dependency audit.
**Release** (signing, packaging, publishing, rollout) and post-release **feedback** are outside the
flow: they involve keys, money and public actions that stay with you. The previous nine-skill flow,
which had release and feedback steps, is archived in `legacy/` (Windows PowerShell reference only).

Honest limits / Giới hạn: the flow cannot technically stop an agent that ignores its instructions
from editing `state.json`; it makes this detectable (`flow.py` and `sdf_scan.py` are hashed at
`init` and a warning appears in `status` and in every gate report) and keeps approvals human
(`approve` needs a terminal; a non-interactive approval is labelled as such). `run-tests` measures
the peak memory of the launched process only (Windows: peak working set; Linux and macOS: peak
resident set of child processes) and writes NOT MEASURED when the platform cannot report it.

## Files / Cấu trúc

```
flow.py            fixed orchestrator (steps, tasks, gates, reports) — LLM must not edit
sdf_scan.py        secret scan and dependency audit used by the Verify step
constitution.md    invariant rules + decision taxonomy (D1/D2/D3)
templates/         artifact templates (spec, plan, tasks, verify-plan, USER_GUIDE, deliverables)
.claude/skills/    4 step skills (Claude Code) — source of truth
.agents/skills/    the same 4 skills (Codex)           } mirrored by tools/sync_skills.py
.dsh/skills/       the same 4 skills (DeepSeek Harness) }
tools/             install.py, sync_skills.py, verify_skills.py (cross-platform Python)
tests/             pytest suite (unit + end-to-end through the CLI)
legacy/            the previous nine-skill flow, archived for reference
```

## Develop / Phát triển

```bash
python -m pip install pytest
python tools/sync_skills.py            # after editing .claude/skills
python tools/verify_skills.py          # skills, documented commands, templates, tests
python -m pytest
```

`verify_skills.py` also checks that every `flow.py` command shown in this README and in the skills
exists with the options used, so the documentation cannot drift from the code.

## License / Giấy phép

Apache License 2.0. See / xem `LICENSE` và `NOTICE`.

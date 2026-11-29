"""Spec-driven development (SDD) flow orchestrator — single source of truth.

This file defines the fixed workflow (steps, tasks, gates) and manages the
per-project state. The LLM agent runs this file via its CLI and writes only
the current task's output files. It must NEVER modify this file, `state.json`,
or any gate report. The flow and gates are enforced here, in code, not by the
LLM.

Runs on Python 3.12 with the standard library only.
"""
from __future__ import annotations

import argparse
import copy
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path

# ---------------------------------------------------------------------------
# Fixed workflow definition
# ---------------------------------------------------------------------------

STEPS: tuple[str, ...] = ("specify", "plan", "implement", "verify")

TASKS: dict[str, list[str]] = {
    "specify": ["research", "analyze-codebase", "write-spec", "clarify"],
    "plan": ["design", "breakdown-tasks", "verify-plan"],
    "implement": ["implement-task", "run-tests", "regression-additive"],
    "verify": [
        "trace",
        "synthesize-issues",
        "run-verify-plan",
        "gate-report",
        "verify-deliverables",
    ],
}

# Tasks that only exist in a given mode (key: mode -> step -> tasks).
MODE_TASKS: dict[str, dict[str, list[str]]] = {
    "modify": {
        "specify": ["analyze-codebase"],
        "implement": ["regression-additive"],
    }
}

# The mandatory deliverables, checked by the Verify gate for every project.
# USER_GUIDE.md is the single mandatory user document (spec section 10).
MANDATORY_DELIVERABLES: list[dict] = [
    {
        "name": "USER_GUIDE.md",
        "path": "USER_GUIDE.md",
        "required": True,
        "sections": [
            "Description",
            "System requirements + Installation",
            "Usage",
            "Configuration",
            "FAQ / Troubleshooting",
            "Uninstall",
        ],
    },
    {"name": "README.md", "path": "README.md", "required": True},
]

SOURCE_EXTENSIONS = {
    ".py", ".js", ".ts", ".tsx", ".jsx", ".rs", ".c", ".cpp", ".cc", ".h",
    ".hpp", ".java", ".go", ".rb", ".php", ".sh", ".cs", ".swift", ".kt",
}
IGNORED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", "venv", ".venv", "docs",
    "__pycache__", ".superpowers",
}


def _state_path(project_dir: Path) -> Path:
    return project_dir / "docs" / "sdf" / "state.json"


def _empty_state(project_dir: Path, mode: str) -> dict:
    return {
        "version": 1,
        "project_dir": str(project_dir.resolve()),
        "mode": mode,
        "profile": {"role": "", "technical": "auto"},
        "steps": {
            s: {
                "status": "not_started",
                "tasks_done": [],
                "approved_by": None,
                "approved_at": None,
            }
            for s in STEPS
        },
        "deliverables": copy.deepcopy(MANDATORY_DELIVERABLES),
        "decisions": [],
    }


# ---------------------------------------------------------------------------
# State + mode detection
# ---------------------------------------------------------------------------

def detect_mode(project_dir: Path) -> str:
    """Return "build-new" if no source files exist, else "modify"."""
    root = project_dir.resolve()
    for p in project_dir.rglob("*"):
        if not p.is_file():
            continue
        parts = p.relative_to(root).parts
        if any(part in IGNORED_DIRS for part in parts):
            continue
        if p.suffix.lower() in SOURCE_EXTENSIONS:
            return "modify"
    return "build-new"


def init(project_dir: Path, mode: str | None) -> dict:
    """Create docs/sdf/state.json for a project and return the state."""
    mode = mode or detect_mode(project_dir)
    state = _empty_state(project_dir, mode)
    save_state(project_dir, state)
    return state


def load_state(project_dir: Path) -> dict:
    return json.loads(_state_path(project_dir).read_text(encoding="utf-8"))


def save_state(project_dir: Path, state: dict) -> None:
    path = _state_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(state, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )


# ---------------------------------------------------------------------------
# Step/task ordering
# ---------------------------------------------------------------------------

def effective_tasks(state: dict, step: str) -> list[str]:
    """Tasks for a step in this project's mode (mode-only tasks filtered)."""
    tasks = list(TASKS[step])
    if state["mode"] == "build-new":
        modify_only = MODE_TASKS.get("modify", {}).get(step, [])
        tasks = [t for t in tasks if t not in modify_only]
    return tasks


def next_step(state: dict) -> str | None:
    """First step not yet approved or skipped."""
    for s in STEPS:
        if state["steps"][s]["status"] not in ("approved", "skipped"):
            return s
    return None


def next_task(state: dict) -> tuple[str, str] | None:
    """(step, task) of the next undone task, or None if the flow is done."""
    step = next_step(state)
    if step is None:
        return None
    done = state["steps"][step]["tasks_done"]
    for task in effective_tasks(state, step):
        if task not in done:
            return (step, task)
    return None


def mark_task_done(state: dict, step: str, task: str) -> dict:
    """Record a task as done (mutates state in place)."""
    if task not in state["steps"][step]["tasks_done"]:
        state["steps"][step]["tasks_done"].append(task)
    return state


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------

GATES: dict[str, str] = {
    "specify": "G1",
    "plan": "G2",
    "implement": "G3",
    "verify": "G4",
}

# Primary output files per step (checked by the Draft gate), relative to
# <project_dir>/docs/sdf/.
OUTPUT_FILES: dict[str, list[str]] = {
    "specify": ["spec.md"],
    "plan": ["plan.md", "tasks.md", "verify-plan.md"],
    "implement": ["test-report.md"],
    "verify": ["traceability.md", "issues.md", "verify-result.md"],
}


def run_gate(state: dict, step: str) -> list[str]:
    """Run the machine gates for a step. Returns a list of FAIL lines (empty = pass)."""
    fails: list[str] = []
    project_dir = Path(state["project_dir"])
    sdf = project_dir / "docs" / "sdf"

    # Entry: every earlier step must be approved or skipped.
    idx = STEPS.index(step)
    for s in STEPS[:idx]:
        status = state["steps"][s]["status"]
        if status not in ("approved", "skipped"):
            fails.append(
                f"FAIL [entry]: earlier step '{s}' is {status}, not approved"
            )

    # Draft: each output file exists and has no TODO(sdf).
    for f in OUTPUT_FILES.get(step, []):
        p = sdf / f
        if not p.exists():
            fails.append(f"FAIL [draft]: missing {f}")
            continue
        text = p.read_text(encoding="utf-8")
        if "TODO(sdf)" in text:
            fails.append(f"FAIL [draft]: {f} contains TODO(sdf)")

    # Evidence: NOT MEASURED requires a waiver in the decisions ledger.
    for f in OUTPUT_FILES.get(step, []):
        p = sdf / f
        if p.exists() and "NOT MEASURED" in p.read_text(encoding="utf-8"):
            if not any(d.get("type") == "waiver" for d in state.get("decisions", [])):
                fails.append(
                    f"FAIL [evidence]: {f} has NOT MEASURED without a waiver"
                )

    # Modify-track: enforce minimal change on implement.
    if step == "implement" and state["mode"] == "modify":
        fails += minimal_change_gate(state, project_dir)

    # Verify: enforce the deliverables contract.
    if step == "verify":
        fails += verify_deliverables(state, project_dir)

    return fails


def _all_source_files(project_dir: Path) -> list[str]:
    root = project_dir.resolve()
    out = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        parts = p.relative_to(root).parts
        if any(part in IGNORED_DIRS for part in parts):
            continue
        if p.suffix.lower() in SOURCE_EXTENSIONS:
            out.append("/".join(parts))
    return out


def _changed_files(project_dir: Path) -> list[str]:
    """Files changed vs HEAD (git), or all source files when not a git repo."""
    root = Path(project_dir).resolve()
    try:
        r = subprocess.run(
            ["git", "-C", str(root), "diff", "--name-only", "HEAD"],
            capture_output=True, text=True, timeout=10,
        )
        if r.returncode == 0:
            return [l.strip() for l in r.stdout.splitlines() if l.strip()]
    except (FileNotFoundError, subprocess.TimeoutExpired):
        pass
    return _all_source_files(root)


def minimal_change_gate(state: dict, project_dir: Path) -> list[str]:
    """Modify-track check: every changed file must be in the approved scope,
    and every UI file must be in the approved UI-change list."""
    fails: list[str] = []
    scope = state["steps"]["implement"].get("scope", [])
    ui_approved = state["steps"]["implement"].get("ui_changes_approved", [])
    for rel in _changed_files(project_dir):
        if rel not in scope:
            fails.append(
                f"FAIL [minimal-change]: {rel} changed outside approved scope"
            )
            continue
        if "ui" in rel.lower() and rel not in ui_approved:
            fails.append(
                f"FAIL [minimal-change]: UI change {rel} not approved"
            )
    return fails


def set_scope(state: dict, files: list[str], ui_files: list[str]) -> dict:
    """Record the approved modify scope and UI changes (human decision at G2)."""
    new = copy.deepcopy(state)
    new["steps"]["implement"]["scope"] = list(files)
    new["steps"]["implement"]["ui_changes_approved"] = list(ui_files)
    return new


def run_task(state: dict, step: str, task: str) -> dict:
    """Mark a task done (used by the run-task CLI). Mutates and returns state."""
    mark_task_done(state, step, task)
    return state


def verify_deliverables(state: dict, project_dir: Path) -> list[str]:
    """Check every required deliverable exists at its recorded path, with its
    required sections (used by the Verify gate)."""
    fails: list[str] = []
    root = Path(project_dir).resolve()
    for d in state.get("deliverables", []):
        if not d.get("required"):
            continue
        name = d["name"]
        path = root / d["path"]
        if not path.exists():
            fails.append(
                f"FAIL [deliverables]: {name} missing at {d['path']}"
            )
            continue
        text = path.read_text(encoding="utf-8")
        for section in d.get("sections", []):
            if f"## {section}" not in text:
                fails.append(
                    f"FAIL [deliverables]: {name} missing section '{section}'"
                )
    return fails


# ---------------------------------------------------------------------------
# Approval + reports
# ---------------------------------------------------------------------------

def approve(state: dict, step: str, who: str) -> dict:
    """Record a human approval. Returns a new state (does not mutate the input)."""
    new = copy.deepcopy(state)
    new["steps"][step]["status"] = "approved"
    new["steps"][step]["approved_by"] = who
    new["steps"][step]["approved_at"] = datetime.now(timezone.utc).isoformat()
    return new


def reject(state: dict, step: str, reason: str) -> dict:
    """Record a human rejection; the step awaits the user. Returns a new state."""
    new = copy.deepcopy(state)
    new["steps"][step]["status"] = "awaiting_user"
    new["steps"][step]["reject_reason"] = reason
    return new


def _read_section(sdf: Path, filename: str) -> list[str]:
    p = sdf / filename
    if p.exists():
        return p.read_text(encoding="utf-8").splitlines()
    return ["- MISSING"]


def generate_gate_report(state: dict, step: str) -> str:
    """Render the machine-generated gate report for a step."""
    sdf = Path(state["project_dir"]) / "docs" / "sdf"
    gate = GATES[step]
    fails = run_gate(state, step)

    lines = [f"# {gate} — {step} gate report", ""]
    lines.append("## Results")
    lines += [f"- {f}" for f in fails] if fails else ["- all machine gates passed"]
    lines.append("")
    lines.append("## Issues")
    lines += _read_section(sdf, "issues.md")
    lines.append("")
    lines.append("## Test cases")
    lines += _read_section(sdf, "test-report.md")
    lines.append("")
    lines.append("## Traceability")
    lines += _read_section(sdf, "traceability.md")
    lines.append("")
    lines.append("## NFR evidence")
    lines += _read_section(sdf, "nfr-evidence.md")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _cmd_init(args: argparse.Namespace) -> None:
    project_dir = Path(args.project)
    state = init(project_dir, args.mode)
    print(f"Initialized {state['mode']} flow in {state['project_dir']}")


def _cmd_status(args: argparse.Namespace) -> None:
    state = load_state(Path(args.project))
    print(f"mode: {state['mode']}")
    for s in STEPS:
        print(f"{s:<10} {state['steps'][s]['status']}")


def _cmd_next(args: argparse.Namespace) -> None:
    state = load_state(Path(args.project))
    nt = next_task(state)
    if nt is None:
        print("no next task")
    else:
        print(f"next: {nt[0]} / {nt[1]}")


def _cmd_gate(args: argparse.Namespace) -> None:
    project_dir = Path(args.project)
    state = load_state(project_dir)
    fails = run_gate(state, args.step)
    report = generate_gate_report(state, args.step)
    out = project_dir / "docs" / "sdf" / "gate-reports" / f"{GATES[args.step]}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(f"gate {GATES[args.step]} for '{args.step}': {'FAIL' if fails else 'PASS'}")
    for f in fails:
        print(f)
    print(f"report written to {out}")


def _cmd_approve(args: argparse.Namespace) -> None:
    project_dir = Path(args.project)
    state = load_state(project_dir)
    new = approve(state, args.step, args.who)
    save_state(project_dir, new)
    print(f"{args.step} approved by {args.who}")


def _cmd_reject(args: argparse.Namespace) -> None:
    project_dir = Path(args.project)
    state = load_state(project_dir)
    new = reject(state, args.step, args.reason)
    save_state(project_dir, new)
    print(f"{args.step} rejected: {args.reason}")


def _cmd_run_task(args: argparse.Namespace) -> None:
    project_dir = Path(args.project)
    state = load_state(project_dir)
    run_task(state, args.step, args.task)
    save_state(project_dir, state)
    nt = next_task(state)
    print(f"done {args.step}/{args.task}; next: {nt[0]}/{nt[1]}" if nt else f"done {args.step}/{args.task}")


def _cmd_scope(args: argparse.Namespace) -> None:
    project_dir = Path(args.project)
    state = load_state(project_dir)
    files = [f for f in (args.files or "").split(",") if f.strip()]
    ui_files = [f for f in (args.ui_files or "").split(",") if f.strip()]
    new = set_scope(state, files, ui_files)
    save_state(project_dir, new)
    print(f"scope: {files or 'none'}; ui: {ui_files or 'none'}")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="flow", description="SDD flow orchestrator")
    sub = parser.add_subparsers(dest="command", required=True)

    sp = sub.add_parser("init", help="Initialize a project (auto-detects track)")
    sp.add_argument("--project", required=True)
    sp.add_argument("--mode", choices=["build-new", "modify"], default=None)
    sp.set_defaults(func=_cmd_init)

    sp = sub.add_parser("status", help="Show step status")
    sp.add_argument("--project", required=True)
    sp.set_defaults(func=_cmd_status)

    sp = sub.add_parser("next", help="Show the next step/task")
    sp.add_argument("--project", required=True)
    sp.set_defaults(func=_cmd_next)

    sp = sub.add_parser("gate", help="Run machine gates for a step")
    sp.add_argument("--project", required=True)
    sp.add_argument("--step", required=True, choices=STEPS)
    sp.set_defaults(func=_cmd_gate)

    sp = sub.add_parser("approve", help="Human approval of a step")
    sp.add_argument("--project", required=True)
    sp.add_argument("--step", required=True, choices=STEPS)
    sp.add_argument("--who", required=True)
    sp.set_defaults(func=_cmd_approve)

    sp = sub.add_parser("reject", help="Human rejection of a step")
    sp.add_argument("--project", required=True)
    sp.add_argument("--step", required=True, choices=STEPS)
    sp.add_argument("--reason", required=True)
    sp.set_defaults(func=_cmd_reject)

    sp = sub.add_parser("run-task", help="Mark a task done and show the next one")
    sp.add_argument("--project", required=True)
    sp.add_argument("--step", required=True, choices=STEPS)
    sp.add_argument("--task", required=True)
    sp.set_defaults(func=_cmd_run_task)

    sp = sub.add_parser("scope", help="Record the approved modify scope and UI files")
    sp.add_argument("--project", required=True)
    sp.add_argument("--files", default="")
    sp.add_argument("--ui-files", default="")
    sp.set_defaults(func=_cmd_scope)

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

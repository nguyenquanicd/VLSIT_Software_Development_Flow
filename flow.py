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
import json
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
        "deliverables": [],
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
    "verify": ["gate-report.md"],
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

    return fails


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
    state = load_state(Path(args.project))
    fails = run_gate(state, args.step)
    if not fails:
        print(f"gate {GATES[args.step]} for '{args.step}': PASS")
    else:
        print(f"gate {GATES[args.step]} for '{args.step}': FAIL")
        for f in fails:
            print(f)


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

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

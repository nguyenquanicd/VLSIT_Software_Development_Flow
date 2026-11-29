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

    args = parser.parse_args(argv)
    args.func(args)


if __name__ == "__main__":
    main()

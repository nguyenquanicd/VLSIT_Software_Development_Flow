"""Spec-driven development (SDD) flow orchestrator - single source of truth.

This file defines the fixed workflow (steps, tasks, gates) and manages the
per-project state. The LLM agent runs this file via its CLI and writes only
the current task's output files. It must NEVER modify this file, `sdf_scan.py`,
`state.json` or any gate report. The flow and gates are enforced here, in code,
not by the LLM.

Runs on Python 3.9+ (tested on 3.12), standard library only, on Windows,
Linux and macOS.

Exit codes: 0 success, 1 a check failed (gate FAIL, approval refused, scan
findings), 2 usage or state error.
"""
from __future__ import annotations

import argparse
import copy
import fnmatch
import hashlib
import json
import os
import platform
import re
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

EXIT_OK, EXIT_FAIL, EXIT_ERROR = 0, 1, 2
FLOW_DIR_HINT = "python .sdf/flow.py"


class FlowError(Exception):
    """A usage or state error reported to the user without a traceback."""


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
        "review",
        "run-verify-plan",
        "security-scan",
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

# Machine tasks are done by their own flow.py command, never by `run-task`.
MACHINE_TASKS: dict[str, str] = {
    "run-tests": "run-tests -- <test command>",
    "security-scan": "security-scan",
}
# Gate tasks are satisfied by a passing gate; they are not tracked in tasks_done.
GATE_TASKS = frozenset({"gate-report", "verify-deliverables"})

# The mandatory deliverables, checked by the Verify gate for every project.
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

# Directories never scanned for mode detection or change detection.
IGNORED_DIRS = frozenset({
    ".git", ".hg", ".svn", "node_modules", "venv", ".venv", "__pycache__",
    ".superpowers", ".sdf", ".claude", ".agents", ".dsh", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".idea", ".vscode",
})
SDF_REL = "docs/sdf"  # the flow's own record; always ignored

# Files that do not make a project "existing" (docs-only projects are build-new).
META_NAMES = frozenset({".gitignore", ".gitattributes", ".editorconfig"})
META_PREFIXES = ("readme", "license", "licence", "notice", "changelog",
                 "contributing", "code_of_conduct", "authors")

UI_EXTENSIONS = frozenset({
    ".tsx", ".jsx", ".vue", ".svelte", ".html", ".htm", ".css", ".scss", ".sass",
    ".less", ".xaml", ".axml", ".storyboard", ".xib", ".kv", ".ui", ".fxml", ".qml",
})
UI_DIRS = frozenset({
    "ui", "gui", "views", "view", "pages", "components", "screens", "frontend",
    "static", "assets", "layouts", "styles", "widgets",
})
UI_NAME_TOKENS = frozenset({
    "ui", "gui", "view", "views", "screen", "screens", "page", "pages", "component",
    "components", "widget", "widgets", "layout", "layouts", "window", "dialog", "frontend",
})

MAX_BASELINE_FILES = 50000


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _sdf_dir(project_dir: Path) -> Path:
    return Path(project_dir) / "docs" / "sdf"


def _state_path(project_dir: Path) -> Path:
    return _sdf_dir(project_dir) / "state.json"


def _read(path: Path) -> str:
    return Path(path).read_text(encoding="utf-8", errors="replace")


def _flow_digest() -> str:
    """Digest of the flow code itself, to detect edits after `init`."""
    here = Path(__file__).resolve().parent
    digest = hashlib.sha256()
    for name in ("flow.py", "sdf_scan.py"):
        p = here / name
        digest.update(name.encode())
        digest.update(p.read_bytes() if p.exists() else b"")
    return digest.hexdigest()


def _empty_state(project_dir: Path, mode: str) -> dict:
    return {
        "version": 2,
        "project_dir": str(Path(project_dir).resolve()),
        "mode": mode,
        "flow_sha256": _flow_digest(),
        "profile": {"role": "", "technical": "auto", "ui_patterns": []},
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


def _migrate(state: dict) -> dict:
    state.setdefault("decisions", [])
    state.setdefault("flow_sha256", "")
    state.setdefault("profile", {}).setdefault("ui_patterns", [])
    state["version"] = 2
    return state


# ---------------------------------------------------------------------------
# File walking, state and mode detection
# ---------------------------------------------------------------------------

def _walk_files(root: Path, skip_docs: bool = False):
    """Yield project files as posix paths relative to root, pruning ignored dirs."""
    root = Path(root).resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        rel_dir = "" if rel_dir == "." else rel_dir
        keep = []
        for d in sorted(dirnames):
            child = f"{rel_dir}/{d}" if rel_dir else d
            if d in IGNORED_DIRS or child == SDF_REL or (skip_docs and child == "docs"):
                continue
            keep.append(d)
        dirnames[:] = keep
        for f in sorted(filenames):
            yield f"{rel_dir}/{f}" if rel_dir else f


def _is_meta(rel: str) -> bool:
    name = rel.rsplit("/", 1)[-1].lower()
    return name in META_NAMES or name.startswith(META_PREFIXES)


def detect_mode(project_dir: Path) -> str:
    """Return "modify" if the project already holds files of its own, else "build-new".

    Language independent: any file other than documentation, licence and VCS meta
    files (and the flow's own folders) means an existing project.
    """
    for rel in _walk_files(Path(project_dir), skip_docs=True):
        if not _is_meta(rel):
            return "modify"
    return "build-new"


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _snapshot(project_dir: Path) -> dict[str, str]:
    root = Path(project_dir).resolve()
    out: dict[str, str] = {}
    for rel in _walk_files(root):
        if len(out) >= MAX_BASELINE_FILES:
            raise FlowError(
                f"project has more than {MAX_BASELINE_FILES} files; "
                "cannot snapshot a baseline for change detection"
            )
        try:
            out[rel] = _sha256_file(root / rel)
        except OSError:
            continue
    return out


def _baseline_path(project_dir: Path) -> Path:
    return _sdf_dir(project_dir) / "baseline.json"


def _write_baseline(project_dir: Path) -> None:
    path = _baseline_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"created_at": _now(), "files": _snapshot(project_dir)}
    path.write_text(json.dumps(payload, indent=1, sort_keys=True) + "\n", encoding="utf-8")


def init(project_dir: Path, mode: str | None, force: bool = False) -> dict:
    """Create docs/sdf/state.json for a project and return the state.

    Refuses to overwrite an existing flow (it would erase every approval) unless
    `force` is set; the old state is then kept as state.json.bak-<timestamp>.
    """
    project_dir = Path(project_dir)
    path = _state_path(project_dir)
    if path.exists():
        if not force:
            raise FlowError(
                f"a flow already exists in {project_dir}; "
                "use 'init --force' to start over (the old state is backed up)"
            )
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
        path.replace(path.with_name(f"state.json.bak-{stamp}"))
    mode = mode or detect_mode(project_dir)
    state = _empty_state(project_dir, mode)
    save_state(project_dir, state)
    if mode == "modify":
        _write_baseline(project_dir)
    return state


def load_state(project_dir: Path) -> dict:
    path = _state_path(project_dir)
    if not path.exists():
        raise FlowError(
            f"no flow found in {Path(project_dir).resolve()}; "
            f"run '{FLOW_DIR_HINT} init' in the project root first"
        )
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise FlowError(f"state file is not valid JSON ({path}): {exc}") from exc
    state["project_dir"] = str(Path(project_dir).resolve())
    return _migrate(state)


def save_state(project_dir: Path, state: dict) -> None:
    path = _state_path(project_dir)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(state, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def integrity_warnings(state: dict) -> list[str]:
    recorded = state.get("flow_sha256", "")
    if recorded and recorded != _flow_digest():
        return ["WARN [integrity]: flow.py or sdf_scan.py differs from the version used at init; "
                "check that the agent did not edit the flow"]
    return []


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
    """(step, task) of the next undone task, or None when the step's tasks are done.

    Gate tasks are satisfied by the gate itself and are never returned.
    """
    step = next_step(state)
    if step is None:
        return None
    done = state["steps"][step]["tasks_done"]
    for task in effective_tasks(state, step):
        if task in GATE_TASKS:
            continue
        if task not in done:
            return (step, task)
    return None


def pending_tasks(state: dict, step: str) -> list[str]:
    done = state["steps"][step]["tasks_done"]
    return [t for t in effective_tasks(state, step) if t not in GATE_TASKS and t not in done]


def mark_task_done(state: dict, step: str, task: str) -> dict:
    """Record a task as done (mutates state in place)."""
    if task not in state["steps"][step]["tasks_done"]:
        state["steps"][step]["tasks_done"].append(task)
    return state


def run_task(state: dict, step: str, task: str) -> dict:
    """Validate and record a task as done (used by the run-task CLI). Mutates state."""
    current = next_step(state)
    if current is None:
        raise FlowError("the flow is complete; there is no task to run")
    if step != current:
        raise FlowError(f"step '{step}' is not the current step; the current step is '{current}'")
    if task not in effective_tasks(state, step):
        raise FlowError(f"'{task}' is not a task of step '{step}' in {state['mode']} mode: "
                        f"{', '.join(effective_tasks(state, step))}")
    if task in MACHINE_TASKS:
        raise FlowError(f"'{task}' is done by flow.py itself: {FLOW_DIR_HINT} {MACHINE_TASKS[task]}")
    if task in GATE_TASKS:
        raise FlowError(f"'{task}' is satisfied by the gate: run '{FLOW_DIR_HINT} gate --step {step}'")
    expected = next_task(state)
    done = state["steps"][step]["tasks_done"]
    if task not in done and expected is not None and expected[1] != task:
        raise FlowError(f"tasks run in order: the next task of '{step}' is '{expected[1]}', not '{task}'")
    mark_task_done(state, step, task)
    _touch_in_progress(state, step)
    return state


def _touch_in_progress(state: dict, step: str) -> None:
    st = state["steps"][step]
    if st["status"] in ("not_started", "reopened", "awaiting_user"):
        st["status"] = "in_progress"


# ---------------------------------------------------------------------------
# Gates
# ---------------------------------------------------------------------------

GATES: dict[str, str] = {
    "specify": "G1",
    "plan": "G2",
    "implement": "G3",
    "verify": "G4",
}

# Primary output files per step, relative to <project_dir>/docs/sdf/.
OUTPUT_FILES: dict[str, list[str]] = {
    "specify": ["research.md", "spec.md", "clarify.md"],
    "plan": ["plan.md", "tasks.md", "verify-plan.md"],
    "implement": ["test-report.md"],
    "verify": ["traceability.md", "issues.md", "review.md", "verify-result.md",
               "security-scan.md"],
}
MODE_OUTPUT_FILES: dict[str, dict[str, list[str]]] = {
    "modify": {"specify": ["analysis.md"]},
}

# Headings (prefix match, case-insensitive) that must exist with real content.
REQUIRED_HEADINGS: dict[str, list[str]] = {
    "spec.md": ["Requirements", "Non-functional", "Constraints", "Deliverables", "Priorities"],
    "plan.md": ["Architecture", "Decisions", "UI changes", "Test plan"],
    "tasks.md": ["Tasks"],
    "verify-plan.md": ["Test list", "Metrics", "Pass/Fail thresholds", "Review procedure"],
}

REQ_RE = re.compile(r"\bREQ-[A-Za-z0-9]+(?:[-_][A-Za-z0-9]+)*\b")


def output_files(state: dict, step: str) -> list[str]:
    files = list(OUTPUT_FILES.get(step, []))
    files += MODE_OUTPUT_FILES.get(state["mode"], {}).get(step, [])
    return files


def _sections(text: str) -> dict[str, list[str]]:
    """Map each '## heading' to the body lines below it."""
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        if line.startswith("## "):
            current = line[3:].strip()
            sections[current] = []
        elif line.startswith("# "):
            current = None
        elif current is not None:
            sections[current].append(line)
    return sections


def _find_section(sections: dict[str, list[str]], prefix: str):
    for name, body in sections.items():
        if name.lower().startswith(prefix.lower()):
            return name, body
    return None


def _has_body(lines: list[str]) -> bool:
    return any(l.strip() and not l.lstrip().startswith("#") for l in lines)


def check_headings(filename: str, text: str, required: list[str], tag: str = "draft") -> list[str]:
    fails: list[str] = []
    sections = _sections(text)
    for prefix in required:
        found = _find_section(sections, prefix)
        if found is None:
            fails.append(f"FAIL [{tag}]: {filename} missing section '{prefix}'")
        elif not _has_body(found[1]):
            fails.append(f"FAIL [{tag}]: {filename} section '{prefix}' is empty")
    return fails


def _waived(state: dict, item: str) -> bool:
    return any(d.get("type") == "waiver" and d.get("item") in (item, "*")
               for d in state.get("decisions", []))


def _body_text(text: str) -> str:
    return "\n".join(l for l in text.splitlines() if not l.lstrip().startswith("#"))


def run_gate(state: dict, step: str) -> list[str]:
    """Run the machine gates for a step. Returns a list of FAIL lines (empty = pass)."""
    fails: list[str] = []
    project_dir = Path(state["project_dir"])
    sdf = _sdf_dir(project_dir)

    # Entry: every earlier step must be approved or skipped.
    for s in STEPS[:STEPS.index(step)]:
        status = state["steps"][s]["status"]
        if status not in ("approved", "skipped"):
            fails.append(f"FAIL [entry]: earlier step '{s}' is {status}, not approved")

    # Tasks: every task of the step is done (gate tasks are satisfied by this gate).
    for task in pending_tasks(state, step):
        hint = f" ({FLOW_DIR_HINT} {MACHINE_TASKS[task]})" if task in MACHINE_TASKS else ""
        fails.append(f"FAIL [tasks]: task '{task}' of step '{step}' is not done{hint}")

    # Draft: each output file exists, has no TODO(sdf), has its required content.
    for f in output_files(state, step):
        p = sdf / f
        if not p.exists():
            fails.append(f"FAIL [draft]: missing {f}")
            continue
        text = _read(p)
        if "TODO(sdf)" in text:
            fails.append(f"FAIL [draft]: {f} contains TODO(sdf)")
        if not text.strip():
            fails.append(f"FAIL [draft]: {f} is empty")
        fails += check_headings(f, text, REQUIRED_HEADINGS.get(f, []))

    # Evidence: NOT MEASURED requires a waiver naming the file (or "*").
    for f in output_files(state, step):
        p = sdf / f
        if p.exists() and "NOT MEASURED" in _read(p) and not _waived(state, f):
            fails.append(f"FAIL [evidence]: {f} has NOT MEASURED without a waiver "
                         f"({FLOW_DIR_HINT} waive --step {step} --item {f} --reason ... --who ...)")

    if step == "specify":
        fails += _specify_checks(sdf)
    if step == "plan":
        fails += _plan_checks(sdf)
    if step == "implement":
        fails += _implement_checks(state, project_dir)
    if step == "verify":
        fails += _verify_checks(state, project_dir, sdf)
    return fails


def _requirement_ids(sdf: Path) -> list[str]:
    spec = sdf / "spec.md"
    if not spec.exists():
        return []
    return sorted(set(REQ_RE.findall(_read(spec))))


def _specify_checks(sdf: Path) -> list[str]:
    fails: list[str] = []
    spec = sdf / "spec.md"
    if not spec.exists():
        return fails
    text = _read(spec)
    if "TODO(sdf)" not in text and not REQ_RE.search(text):
        fails.append("FAIL [spec]: spec.md has no requirement id (use REQ-001, REQ-002, ...)")
    body = _body_text(text)
    for nfr in ("NFR-RES", "NFR-SEC", "NFR-COST"):
        if "TODO(sdf)" not in text and nfr not in body:
            fails.append(f"FAIL [spec]: spec.md has no {nfr} requirement")
    return fails


def _plan_checks(sdf: Path) -> list[str]:
    tasks = sdf / "tasks.md"
    if not tasks.exists():
        return []
    text = _read(tasks)
    return [f"FAIL [trace]: {req} has no task in tasks.md"
            for req in _requirement_ids(sdf) if req not in text]


def _implement_checks(state: dict, project_dir: Path) -> list[str]:
    fails: list[str] = []
    if not any(not _is_meta(r) for r in _walk_files(project_dir, skip_docs=True)):
        fails.append("FAIL [implement]: the project has no files besides documentation")
    run = state["steps"]["implement"].get("test_run")
    if not _waived(state, "tests"):
        if not run:
            fails.append(f"FAIL [evidence]: tests were never run ({FLOW_DIR_HINT} run-tests -- <command>)")
        elif run.get("exit_code") != 0:
            fails.append(f"FAIL [evidence]: the last test run failed (exit code {run.get('exit_code')})")
    if state["mode"] == "modify":
        fails += minimal_change_gate(state, project_dir)
    return fails


def _verify_checks(state: dict, project_dir: Path, sdf: Path) -> list[str]:
    fails: list[str] = []
    trace = sdf / "traceability.md"
    if trace.exists():
        text = _read(trace)
        fails += [f"FAIL [trace]: {req} is missing from traceability.md"
                  for req in _requirement_ids(sdf) if req not in text]
    scan = state["steps"]["verify"].get("security_scan")
    if scan is None:
        fails.append(f"FAIL [security]: security scan not run ({FLOW_DIR_HINT} security-scan)")
    else:
        if scan.get("secret_findings", 0) and not _waived(state, "secrets"):
            fails.append(f"FAIL [security]: {scan['secret_findings']} secret finding(s); rotate and remove, "
                         "or waive item 'secrets'")
        deps_bad = scan.get("dep_findings", 0) + scan.get("dep_errors", 0) + scan.get("dep_not_audited", 0)
        if deps_bad and not _waived(state, "deps"):
            fails.append(f"FAIL [security]: dependency audit not clean (findings {scan.get('dep_findings', 0)}, "
                         f"errors {scan.get('dep_errors', 0)}, not audited {scan.get('dep_not_audited', 0)}); "
                         "fix, install the tool, or waive item 'deps'")
    fails += verify_deliverables(state, project_dir)
    return fails


# ---------------------------------------------------------------------------
# Modify track: minimal change gate (baseline snapshot, VCS independent)
# ---------------------------------------------------------------------------

def changed_files(project_dir: Path) -> dict[str, str]:
    """Files added, modified or deleted since the baseline taken at `init`."""
    path = _baseline_path(project_dir)
    if not path.exists():
        raise FlowError("no baseline snapshot; run 'init --force --mode modify' before changing code")
    base = json.loads(path.read_text(encoding="utf-8"))["files"]
    now = _snapshot(project_dir)
    changes: dict[str, str] = {}
    for rel, digest in now.items():
        if rel not in base:
            changes[rel] = "added"
        elif base[rel] != digest:
            changes[rel] = "modified"
    for rel in base:
        if rel not in now:
            changes[rel] = "deleted"
    return changes


def _in_list(rel: str, patterns: list[str]) -> bool:
    for pattern in patterns:
        p = pattern.strip().replace("\\", "/")
        if not p:
            continue
        if rel == p or (p.endswith("/") and rel.startswith(p)) or fnmatch.fnmatchcase(rel, p):
            return True
    return False


def _is_ui(rel: str, state: dict) -> bool:
    lower = rel.lower()
    parts = lower.split("/")
    name = parts[-1]
    stem, ext = os.path.splitext(name)
    if ext in UI_EXTENSIONS or any(d in UI_DIRS for d in parts[:-1]):
        return True
    if set(re.split(r"[_\-.\s]+", stem)) & UI_NAME_TOKENS:
        return True
    return _in_list(rel, state.get("profile", {}).get("ui_patterns", []))


def minimal_change_gate(state: dict, project_dir: Path) -> list[str]:
    """Modify-track check: every changed file must be in the approved scope, and
    every UI file must be in the approved UI-change list."""
    fails: list[str] = []
    impl = state["steps"]["implement"]
    scope = impl.get("scope", [])
    ui_approved = impl.get("ui_changes_approved", [])
    try:
        changes = changed_files(project_dir)
    except FlowError as exc:
        return [f"FAIL [minimal-change]: {exc}"]
    for rel, kind in sorted(changes.items()):
        if not _in_list(rel, scope):
            fails.append(f"FAIL [minimal-change]: {rel} ({kind}) changed outside approved scope")
            continue
        if _is_ui(rel, state) and not _in_list(rel, ui_approved):
            fails.append(f"FAIL [minimal-change]: UI change {rel} not approved")
    return fails


def set_scope(state: dict, files: list[str], ui_files: list[str],
              ui_patterns: list[str] | None = None) -> dict:
    """Record the approved modify scope and UI changes (human decision at G2)."""
    new = copy.deepcopy(state)
    new["steps"]["implement"]["scope"] = list(files)
    new["steps"]["implement"]["ui_changes_approved"] = list(ui_files)
    if ui_patterns is not None:
        new["profile"]["ui_patterns"] = list(ui_patterns)
    return new


# ---------------------------------------------------------------------------
# Deliverables
# ---------------------------------------------------------------------------

def verify_deliverables(state: dict, project_dir: Path) -> list[str]:
    """Check every required deliverable exists at its recorded path, with its
    required sections filled (used by the Verify gate)."""
    fails: list[str] = []
    root = Path(project_dir).resolve()
    for d in state.get("deliverables", []):
        if not d.get("required"):
            continue
        name = d["name"]
        path = root / d["path"]
        if not path.exists():
            fails.append(f"FAIL [deliverables]: {name} missing at {d['path']}")
            continue
        text = _read(path)
        if "TODO(sdf)" in text:
            fails.append(f"FAIL [deliverables]: {name} contains TODO(sdf)")
        for section in d.get("sections", []):
            found = _find_section(_sections(text), section)
            if found is None:
                fails.append(f"FAIL [deliverables]: {name} missing section '{section}'")
            elif not _has_body(found[1]):
                fails.append(f"FAIL [deliverables]: {name} section '{section}' is empty")
    return fails


# ---------------------------------------------------------------------------
# Approval, rejection, change control, decisions
# ---------------------------------------------------------------------------

def check_approvable(state: dict, step: str) -> list[str]:
    """Reasons an approval must be refused (empty = approvable)."""
    if state["steps"][step]["status"] == "approved":
        return [f"FAIL [approve]: step '{step}' is already approved"]
    return run_gate(state, step)


def approve(state: dict, step: str, who: str, via: str = "interactive") -> dict:
    """Record a human approval. Returns a new state (does not mutate the input)."""
    new = copy.deepcopy(state)
    new["steps"][step]["status"] = "approved"
    new["steps"][step]["approved_by"] = who
    new["steps"][step]["approved_at"] = _now()
    new["steps"][step]["approved_via"] = via
    return new


def reject(state: dict, step: str, reason: str, redo: list[str] | None = None) -> dict:
    """Record a human rejection; the step awaits rework. Returns a new state."""
    new = copy.deepcopy(state)
    st = new["steps"][step]
    st["status"] = "awaiting_user"
    st["reject_reason"] = reason
    st["approved_by"] = st["approved_at"] = None
    for task in redo or []:
        if task in st["tasks_done"]:
            st["tasks_done"].remove(task)
    return new


def reopen(state: dict, step: str, reason: str, who: str) -> dict:
    """Change control: reopen `step` and every later step (their work may be invalid)."""
    new = copy.deepcopy(state)
    for s in STEPS[STEPS.index(step):]:
        st = new["steps"][s]
        st["status"] = "reopened"
        st["tasks_done"] = []
        st["approved_by"] = st["approved_at"] = None
    new["decisions"].append({"type": "reopen", "step": step, "reason": reason,
                             "who": who, "at": _now()})
    return new


def add_waiver(state: dict, step: str, item: str, reason: str, who: str) -> dict:
    new = copy.deepcopy(state)
    new["decisions"].append({"type": "waiver", "step": step, "item": item,
                             "reason": reason, "who": who, "at": _now()})
    return new


def add_decision(state: dict, level: str, title: str, why: str, who: str = "") -> dict:
    new = copy.deepcopy(state)
    new["decisions"].append({"type": "decision", "level": level, "title": title,
                             "why": why, "who": who, "at": _now()})
    return new


def render_decisions(state: dict) -> str:
    lines = ["# Decisions and waivers", ""]
    entries = state.get("decisions", [])
    if not entries:
        lines.append("- none")
    for d in entries:
        kind = d.get("type")
        if kind == "decision":
            lines.append(f"- [{d.get('level')}] {d.get('title')} - {d.get('why')} ({d.get('at')})")
        elif kind == "waiver":
            lines.append(f"- [waiver:{d.get('step')}] {d.get('item')} - {d.get('reason')} "
                         f"(by {d.get('who')}, {d.get('at')})")
        elif kind == "reopen":
            lines.append(f"- [reopen:{d.get('step')}] {d.get('reason')} (by {d.get('who')}, {d.get('at')})")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Reports
# ---------------------------------------------------------------------------

def _read_section(sdf: Path, filename: str) -> list[str]:
    p = sdf / filename
    if p.exists():
        return _read(p).splitlines()
    return ["- MISSING"]


def generate_gate_report(state: dict, step: str, fails: list[str] | None = None) -> str:
    """Render the machine-generated gate report for a step."""
    sdf = _sdf_dir(Path(state["project_dir"]))
    gate = GATES[step]
    if fails is None:
        fails = run_gate(state, step)

    lines = [f"# {gate} - {step} gate report", ""]
    lines.append("## Results")
    lines += [f"- {f}" for f in fails] if fails else ["- all machine gates passed"]
    lines += [f"- {w}" for w in integrity_warnings(state)]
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
    run = state["steps"]["implement"].get("test_run")
    if run:
        lines.append(f"- test run: exit {run.get('exit_code')}, {run.get('duration_s')} s, "
                     f"peak memory {run.get('peak_rss_mb')} MB")
    lines += _read_section(sdf, "nfr-evidence.md") if (sdf / "nfr-evidence.md").exists() else []
    lines.append("")
    lines.append("## Waivers and decisions")
    lines += render_decisions(state).splitlines()[2:]
    lines.append("")
    lines.append("## Approvals")
    for s in STEPS:
        st = state["steps"][s]
        if st["status"] == "approved":
            lines.append(f"- {s}: approved by {st['approved_by']} at {st['approved_at']} "
                         f"({st.get('approved_via', 'interactive')})")
    if not any(state["steps"][s]["status"] == "approved" for s in STEPS):
        lines.append("- none yet")
    return "\n".join(lines) + "\n"


# ---------------------------------------------------------------------------
# Machine tasks: run-tests (with measured evidence) and security-scan
# ---------------------------------------------------------------------------

def _windows_peak_mb(handle) -> float | None:
    try:
        import ctypes
        from ctypes import wintypes

        class Counters(ctypes.Structure):
            _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                        ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                        ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                        ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                        ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]

        fn = ctypes.windll.kernel32.K32GetProcessMemoryInfo
        fn.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
        fn.restype = wintypes.BOOL
        counters = Counters()
        counters.cb = ctypes.sizeof(Counters)
        if not fn(wintypes.HANDLE(int(handle)), ctypes.byref(counters), counters.cb):
            return None
        return counters.PeakWorkingSetSize / (1024 * 1024)
    except Exception:
        return None


def _unix_children_peak_mb() -> float | None:
    try:
        import resource
        peak = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
        # ru_maxrss is bytes on macOS, kilobytes on Linux and the BSDs.
        return peak / (1024 * 1024) if sys.platform == "darwin" else peak / 1024
    except Exception:
        return None


def execute_tests(project_dir: Path, command: list[str], timeout_s: int) -> dict:
    """Run the test command (no shell) and measure exit code, wall time and peak memory."""
    sdf = _sdf_dir(project_dir)
    sdf.mkdir(parents=True, exist_ok=True)
    log_path = sdf / "test-output.log"
    started = time.monotonic()
    started_utc = _now()
    peak: float | None = None
    timed_out = False
    try:
        with open(log_path, "wb") as log:
            proc = subprocess.Popen(command, cwd=str(project_dir), stdout=log, stderr=subprocess.STDOUT)
            while True:
                try:
                    proc.wait(timeout=0.05)
                    break
                except subprocess.TimeoutExpired:
                    if os.name == "nt":
                        sample = _windows_peak_mb(proc._handle)  # type: ignore[attr-defined]
                        if sample is not None:
                            peak = max(peak or 0.0, sample)
                    if time.monotonic() - started > timeout_s:
                        proc.kill()
                        proc.wait()
                        timed_out = True
                        break
            if os.name == "nt":
                sample = _windows_peak_mb(proc._handle)  # type: ignore[attr-defined]
                if sample is not None:
                    peak = max(peak or 0.0, sample)
            else:
                peak = _unix_children_peak_mb()
    except FileNotFoundError as exc:
        raise FlowError(f"test command not found: {command[0]} ({exc})") from exc
    except OSError as exc:
        raise FlowError(f"cannot start the test command: {exc}") from exc
    return {
        "command": command,
        "exit_code": None if timed_out else proc.returncode,
        "timed_out": timed_out,
        "duration_s": round(time.monotonic() - started, 2),
        "peak_rss_mb": round(peak, 1) if peak is not None else "NOT MEASURED",
        "started_utc": started_utc,
        "finished_utc": _now(),
        "platform": f"{platform.system()} {platform.release()}",
    }


def render_test_report(run: dict, log_path: Path) -> str:
    tail = _read(log_path).splitlines()[-40:] if log_path.exists() else []
    status = "TIMEOUT" if run["timed_out"] else ("PASS" if run["exit_code"] == 0 else "FAIL")
    lines = ["# Test report", "", "## Command", "", "`" + " ".join(run["command"]) + "`", "",
             "## Result", "",
             f"- status: {status}", f"- exit_code: {run['exit_code']}",
             f"- duration_s: {run['duration_s']}", f"- peak_rss_mb: {run['peak_rss_mb']}",
             f"- started_utc: {run['started_utc']}", f"- platform: {run['platform']}", "",
             "## Output (last 40 lines)", "", "```", *tail, "```", ""]
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------

def _project(args: argparse.Namespace) -> Path:
    return Path(args.project)


def _cmd_init(args: argparse.Namespace) -> int:
    state = init(_project(args), args.mode, force=args.force)
    print(f"Initialized {state['mode']} flow in {state['project_dir']}")
    if state["mode"] == "modify":
        print("Baseline snapshot saved (docs/sdf/baseline.json); changes are checked against it.")
    return EXIT_OK


def _cmd_status(args: argparse.Namespace) -> int:
    state = load_state(_project(args))
    print(f"mode: {state['mode']}")
    for s in STEPS:
        total = len([t for t in effective_tasks(state, s) if t not in GATE_TASKS])
        done = total - len(pending_tasks(state, s))
        print(f"{s:<10} {state['steps'][s]['status']:<14} tasks {done}/{total}")
    for w in integrity_warnings(state):
        print(w)
    return EXIT_OK


def _cmd_next(args: argparse.Namespace) -> int:
    state = load_state(_project(args))
    nt = next_task(state)
    step = next_step(state)
    if step is None:
        print("flow complete: every step is approved")
    elif nt is None:
        print(f"all tasks of '{step}' are done: run '{FLOW_DIR_HINT} gate --step {step}', "
              "then ask the human to approve")
    else:
        hint = f" (machine task: {FLOW_DIR_HINT} {MACHINE_TASKS[nt[1]]})" if nt[1] in MACHINE_TASKS else ""
        print(f"next: {nt[0]} / {nt[1]}{hint}")
    return EXIT_OK


def _cmd_gate(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    state = load_state(project_dir)
    fails = run_gate(state, args.step)
    report = generate_gate_report(state, args.step, fails)
    out = _sdf_dir(project_dir) / "gate-reports" / f"{GATES[args.step]}.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(report, encoding="utf-8")
    print(f"gate {GATES[args.step]} for '{args.step}': {'FAIL' if fails else 'PASS'}")
    for line in fails + integrity_warnings(state):
        print(line)
    print(f"report written to {out}")
    return EXIT_FAIL if fails else EXIT_OK


def _cmd_approve(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    who = args.who.strip()
    if not who:
        raise FlowError("--who must name the approving human")
    state = load_state(project_dir)
    fails = check_approvable(state, args.step)
    if fails:
        print(f"approval of '{args.step}' refused:")
        for line in fails:
            print(line)
        return EXIT_FAIL
    # --non-interactive is checked first: isatty() is unreliable for redirected input on
    # Windows (the NUL device reports a terminal), and the flag means "do not prompt".
    if args.non_interactive:
        via = "non-interactive"
        print("WARNING: non-interactive approval is recorded as such in the gate report; "
              "approvals belong to the human, not the agent.")
    elif sys.stdin.isatty():
        try:
            answer = input(f"Approve step '{args.step}' as {who}? Type the step name to confirm: ")
        except EOFError:
            raise FlowError("no terminal input available; run approve in your own terminal, "
                            "or pass --non-interactive for a scripted, human-authorised run") from None
        if answer.strip() != args.step:
            print("approval cancelled")
            return EXIT_FAIL
        via = "interactive"
    else:
        raise FlowError("approval needs a human at a terminal; "
                        "pass --non-interactive only for scripted, human-authorised runs")
    save_state(project_dir, approve(state, args.step, who, via))
    print(f"{args.step} approved by {who} ({via})")
    return EXIT_OK


def _cmd_reject(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    state = load_state(project_dir)
    redo = [t for t in (args.redo or "").split(",") if t.strip()]
    for task in redo:
        if task not in effective_tasks(state, args.step):
            raise FlowError(f"--redo names unknown task '{task}' of step '{args.step}'")
    save_state(project_dir, reject(state, args.step, args.reason, redo))
    print(f"{args.step} rejected: {args.reason}")
    return EXIT_OK


def _cmd_reopen(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    state = load_state(project_dir)
    save_state(project_dir, reopen(state, args.step, args.reason, args.who))
    print(f"reopened '{args.step}' and every later step: {args.reason}")
    return EXIT_OK


def _cmd_run_task(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    state = load_state(project_dir)
    run_task(state, args.step, args.task)
    save_state(project_dir, state)
    nt = next_task(state)
    print(f"done {args.step}/{args.task}; next: {nt[0]}/{nt[1]}" if nt
          else f"done {args.step}/{args.task}; all tasks of '{args.step}' done: run the gate")
    return EXIT_OK


def _cmd_scope(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    state = load_state(project_dir)
    files = [f for f in (args.files or "").split(",") if f.strip()]
    ui_files = [f for f in (args.ui_files or "").split(",") if f.strip()]
    patterns = args.ui_pattern if args.ui_pattern else None
    save_state(project_dir, set_scope(state, files, ui_files, patterns))
    print(f"scope: {files or 'none'}; ui: {ui_files or 'none'}")
    return EXIT_OK


def _cmd_waive(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    if not args.who.strip() or not args.reason.strip():
        raise FlowError("--who and --reason are required for a waiver")
    state = add_waiver(load_state(project_dir), args.step, args.item, args.reason, args.who.strip())
    save_state(project_dir, state)
    (_sdf_dir(project_dir) / "decisions.md").write_text(render_decisions(state), encoding="utf-8")
    print(f"waiver recorded for '{args.item}' ({args.step}) by {args.who}")
    return EXIT_OK


def _cmd_decide(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    if args.level == "D1" and not args.who.strip():
        raise FlowError("a D1 (business) decision needs --who: the user decides")
    state = add_decision(load_state(project_dir), args.level, args.title, args.why, args.who.strip())
    save_state(project_dir, state)
    (_sdf_dir(project_dir) / "decisions.md").write_text(render_decisions(state), encoding="utf-8")
    print(f"{args.level} decision logged: {args.title}")
    return EXIT_OK


def _cmd_run_tests(args: argparse.Namespace) -> int:
    project_dir = _project(args)
    state = load_state(project_dir)
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        raise FlowError("give the test command after '--', for example: run-tests -- pytest -q")
    if next_step(state) != "implement":
        raise FlowError("run-tests belongs to step 'implement', which is not the current step")
    if "implement-task" not in state["steps"]["implement"]["tasks_done"]:
        raise FlowError("finish 'implement-task' (run-task) before running the tests")
    run = execute_tests(project_dir.resolve(), command, args.timeout)
    sdf = _sdf_dir(project_dir)
    (sdf / "test-report.md").write_text(render_test_report(run, sdf / "test-output.log"), encoding="utf-8")
    state["steps"]["implement"]["test_run"] = {k: run[k] for k in (
        "command", "exit_code", "duration_s", "peak_rss_mb", "finished_utc")}
    mark_task_done(state, "implement", "run-tests")
    _touch_in_progress(state, "implement")
    save_state(project_dir, state)
    verdict = "TIMEOUT" if run["timed_out"] else ("PASS" if run["exit_code"] == 0 else "FAIL")
    print(f"tests {verdict}: exit {run['exit_code']}, {run['duration_s']} s, peak {run['peak_rss_mb']} MB")
    print(f"report: {sdf / 'test-report.md'}")
    return EXIT_OK if verdict == "PASS" else EXIT_FAIL


def _cmd_security_scan(args: argparse.Namespace) -> int:
    import sdf_scan

    project_dir = _project(args)
    state = load_state(project_dir)
    if next_step(state) != "verify":
        raise FlowError("security-scan belongs to step 'verify', which is not the current step")
    root = project_dir.resolve()
    secrets = sdf_scan.scan_secrets(root)
    audit = sdf_scan.audit_deps(root)
    sdf = _sdf_dir(project_dir)
    sdf.mkdir(parents=True, exist_ok=True)
    (sdf / "security-scan.md").write_text(sdf_scan.render_markdown(secrets, audit), encoding="utf-8")
    state["steps"]["verify"]["security_scan"] = {
        "secret_findings": len(secrets["findings"]),
        "dep_findings": audit["findings"],
        "dep_errors": audit["errors"],
        "dep_not_audited": audit["not_audited"],
        "at": _now(),
    }
    mark_task_done(state, "verify", "security-scan")
    _touch_in_progress(state, "verify")
    save_state(project_dir, state)
    bad = len(secrets["findings"]) + audit["findings"] + audit["errors"] + audit["not_audited"]
    print(f"security scan: secrets {len(secrets['findings'])}, dependency findings {audit['findings']}, "
          f"errors {audit['errors']}, not audited {audit['not_audited']}")
    print(f"report: {sdf / 'security-scan.md'}")
    return EXIT_FAIL if bad else EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="flow", description="SDD flow orchestrator")
    sub = parser.add_subparsers(dest="command", required=True)

    def add(name: str, help_text: str, func, step: bool = False) -> argparse.ArgumentParser:
        sp = sub.add_parser(name, help=help_text)
        sp.add_argument("--project", default=".", help="project root (default: current directory)")
        if step:
            sp.add_argument("--step", required=True, choices=STEPS)
        sp.set_defaults(func=func)
        return sp

    sp = add("init", "Initialize a project (auto-detects the track)", _cmd_init)
    sp.add_argument("--mode", choices=["build-new", "modify"], default=None)
    sp.add_argument("--force", action="store_true", help="overwrite an existing flow (state is backed up)")

    add("status", "Show step status", _cmd_status)
    add("next", "Show the next step/task", _cmd_next)
    add("gate", "Run machine gates for a step", _cmd_gate, step=True)

    sp = add("approve", "Human approval of a step (runs the gate first)", _cmd_approve, step=True)
    sp.add_argument("--who", required=True)
    sp.add_argument("--non-interactive", action="store_true",
                    help="allow approval without a terminal (recorded in the report)")

    sp = add("reject", "Human rejection of a step", _cmd_reject, step=True)
    sp.add_argument("--reason", required=True)
    sp.add_argument("--redo", default="", help="comma-separated tasks to redo")

    sp = add("reopen", "Change control: reopen a step and every later step", _cmd_reopen, step=True)
    sp.add_argument("--reason", required=True)
    sp.add_argument("--who", required=True)

    sp = add("run-task", "Mark a task done and show the next one", _cmd_run_task, step=True)
    sp.add_argument("--task", required=True)

    sp = add("scope", "Record the approved modify scope and UI files", _cmd_scope)
    sp.add_argument("--files", default="", help="comma-separated files, dir/ prefixes or globs")
    sp.add_argument("--ui-files", default="", help="comma-separated UI files approved for change")
    sp.add_argument("--ui-pattern", action="append", help="extra glob that marks a file as UI (repeatable)")

    sp = add("waive", "Waive a NOT MEASURED or failed evidence item (human)", _cmd_waive, step=True)
    sp.add_argument("--item", required=True, help="file name, or tests / secrets / deps")
    sp.add_argument("--reason", required=True)
    sp.add_argument("--who", required=True)

    sp = add("decide", "Log a D1/D2/D3 decision", _cmd_decide)
    sp.add_argument("--level", required=True, choices=["D1", "D2", "D3"])
    sp.add_argument("--title", required=True)
    sp.add_argument("--why", required=True)
    sp.add_argument("--who", default="")

    sp = add("run-tests", "Run the test command and record measured evidence", _cmd_run_tests)
    sp.add_argument("--timeout", type=int, default=1800, help="seconds (default 1800)")
    sp.add_argument("command", nargs=argparse.REMAINDER, help="-- <test command>")

    add("security-scan", "Run the secret scan and dependency audit", _cmd_security_scan)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except FlowError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_ERROR
    except KeyboardInterrupt:
        print("interrupted", file=sys.stderr)
        return EXIT_ERROR


if __name__ == "__main__":
    sys.exit(main())

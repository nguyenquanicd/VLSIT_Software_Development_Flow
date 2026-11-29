"""Shared sample documents that satisfy the draft gates."""
from pathlib import Path

RESEARCH = "# Research\n- similar product: https://example.org/tool\n"
ANALYSIS = "# Analysis\n- modules: app\n"
SPEC = """# Spec
## Requirements
- REQ-001 GIVEN a user WHEN they run it THEN it prints hello
## Non-functional (NFR-RES / NFR-SEC / NFR-COST)
- NFR-RES-1 uses less than 100 MB
- NFR-SEC-1 reads no credentials
- NFR-COST-1 costs nothing to run
## Constraints
- runs offline
## Deliverables
- USER_GUIDE.md, README.md
## Priorities (MoSCoW)
- Must: REQ-001
"""
CLARIFY = "# Clarify\n- no open question\n"
PLAN = """# Plan
## Architecture
- one module
## Decisions
- option A or B; A chosen, lower RAM
## UI changes
- none
## Test plan
- unit tests
"""
TASKS = "# Tasks\n## Tasks\n- T1 REQ-001 test_hello\n"
VERIFY_PLAN = """# Verify plan
## Test list
- test_hello
## Metrics
- peak memory
## Pass/Fail thresholds
- under 100 MB
## Review procedure
- reviewer reads the diff
"""
TRACE = "# Trace\n| REQ-001 | src/app.py | tests/test_app.py |\n"
ISSUES = "# Issues\n- none\n"
REVIEW = "# Review\n- looks fine\n"
VERIFY_RESULT = "# Verify result\n- test_hello PASS\n"
USER_GUIDE = """# Guide
## Description
A tool.
## System requirements + Installation
Python.
## Usage
Run it.
## Configuration
None.
## FAQ / Troubleshooting
None yet.
## Uninstall
Delete the folder.
"""
README = "# App\nSee USER_GUIDE.md.\n"

SPECIFY_DOCS = {"research.md": RESEARCH, "spec.md": SPEC, "clarify.md": CLARIFY}
PLAN_DOCS = {"plan.md": PLAN, "tasks.md": TASKS, "verify-plan.md": VERIFY_PLAN}
VERIFY_DOCS = {"traceability.md": TRACE, "issues.md": ISSUES, "review.md": REVIEW,
               "verify-result.md": VERIFY_RESULT}


def write_sdf(project: Path, name: str, text: str) -> Path:
    p = Path(project) / "docs" / "sdf" / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


def write_docs(project: Path, docs: dict) -> None:
    for name, text in docs.items():
        write_sdf(project, name, text)

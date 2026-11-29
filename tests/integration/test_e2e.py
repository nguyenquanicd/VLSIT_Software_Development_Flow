"""End-to-end through the real CLI (a subprocess), for both tracks."""
import subprocess
import sys
from pathlib import Path

from helpers import (ANALYSIS, PLAN_DOCS, README, SPECIFY_DOCS, USER_GUIDE, VERIFY_DOCS, write_docs,
                     write_sdf)

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
FLOW = REPO_ROOT / "flow.py"


def run_cli(*args: str, cwd=None):
    result = subprocess.run([sys.executable, str(FLOW), *args], capture_output=True, text=True, cwd=cwd,
                            stdin=subprocess.DEVNULL)
    return result.returncode, result.stdout + result.stderr


def tasks(project, step, names):
    for name in names:
        rc, out = run_cli("run-task", "--step", step, "--task", name, "--project", str(project))
        assert rc == 0, out


def approve(project, step):
    rc, out = run_cli("approve", "--step", step, "--who", "tester", "--non-interactive",
                      "--project", str(project))
    assert rc == 0, out


def gate(project, step):
    return run_cli("gate", "--step", step, "--project", str(project))


def test_e2e_build_new_full_flow(tmp_path):
    p = str(tmp_path)
    assert run_cli("init", "--project", p)[0] == 0
    assert "specify" in run_cli("status", "--project", p)[1]

    rc, out = gate(p, "specify")
    assert rc == 1 and "FAIL" in out  # nothing written yet

    write_docs(tmp_path, SPECIFY_DOCS)
    tasks(p, "specify", ["research", "write-spec", "clarify"])
    assert gate(p, "specify")[0] == 0
    approve(p, "specify")
    assert "design" in run_cli("next", "--project", p)[1]

    write_docs(tmp_path, PLAN_DOCS)
    tasks(p, "plan", ["design", "breakdown-tasks", "verify-plan"])
    assert gate(p, "plan")[0] == 0
    approve(p, "plan")

    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('hello')\n")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text("def test_ok():\n    assert True\n")
    tasks(p, "implement", ["implement-task"])
    rc, out = run_cli("run-tests", "--project", p, "--", sys.executable, "-c", "print('ran')")
    assert rc == 0, out
    assert gate(p, "implement")[0] == 0
    approve(p, "implement")

    write_docs(tmp_path, VERIFY_DOCS)
    (tmp_path / "USER_GUIDE.md").write_text(USER_GUIDE)
    (tmp_path / "README.md").write_text(README)
    tasks(p, "verify", ["trace", "synthesize-issues", "review", "run-verify-plan"])
    rc, out = run_cli("security-scan", "--project", p)
    assert rc == 0, out
    rc, out = gate(p, "verify")
    assert rc == 0, out
    approve(p, "verify")

    assert "flow complete" in run_cli("next", "--project", p)[1]
    report = (tmp_path / "docs" / "sdf" / "gate-reports" / "G4.md").read_text(encoding="utf-8")
    assert "approved by tester" in report and "non-interactive" in report


def test_e2e_cannot_skip_steps_or_approve_early(tmp_path):
    p = str(tmp_path)
    run_cli("init", "--project", p)
    rc, out = run_cli("approve", "--step", "verify", "--who", "x", "--non-interactive", "--project", p)
    assert rc == 1 and "refused" in out
    assert run_cli("run-task", "--step", "plan", "--task", "design", "--project", p)[0] == 2


def test_e2e_modify_track_enforces_the_approved_scope(tmp_path):
    p = str(tmp_path)
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.lua").write_text("print('v1')\n")      # not a language the old list knew
    (tmp_path / "src" / "other.lua").write_text("print('other')\n")
    (tmp_path / "ui").mkdir()
    (tmp_path / "ui" / "screen.lua").write_text("draw()\n")
    rc, out = run_cli("init", "--project", p)
    assert rc == 0 and "Initialized modify" in out

    write_docs(tmp_path, SPECIFY_DOCS)
    write_sdf(tmp_path, "analysis.md", ANALYSIS)
    tasks(p, "specify", ["research", "analyze-codebase", "write-spec", "clarify"])
    assert gate(p, "specify")[0] == 0
    approve(p, "specify")

    write_docs(tmp_path, PLAN_DOCS)
    tasks(p, "plan", ["design", "breakdown-tasks", "verify-plan"])
    assert run_cli("scope", "--files", "src/app.lua,tests/", "--project", p)[0] == 0
    assert gate(p, "plan")[0] == 0
    approve(p, "plan")

    (tmp_path / "src" / "app.lua").write_text("print('v2')\n")
    (tmp_path / "src" / "other.lua").write_text("print('changed too')\n")      # outside scope
    (tmp_path / "ui" / "screen.lua").write_text("draw(more)\n")                # outside scope and UI
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "t.lua").write_text("assert(true)\n")
    tasks(p, "implement", ["implement-task"])
    assert run_cli("run-tests", "--project", p, "--", sys.executable, "-c", "pass")[0] == 0
    tasks(p, "implement", ["regression-additive"])

    rc, out = gate(p, "implement")
    assert rc == 1
    assert "src/other.lua (modified) changed outside approved scope" in out
    assert "ui/screen.lua (modified) changed outside approved scope" in out
    assert "src/app.lua" not in out and "tests/t.lua" not in out

    (tmp_path / "src" / "other.lua").write_text("print('other')\n")            # revert
    (tmp_path / "ui" / "screen.lua").write_text("draw()\n")
    rc, out = gate(p, "implement")
    assert rc == 0, out

import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent.parent
FLOW = REPO_ROOT / "flow.py"


def run_cli(*args: str) -> str:
    result = subprocess.run(
        [sys.executable, str(FLOW), *args],
        capture_output=True,
        text=True,
    )
    return result.stdout + result.stderr


def test_e2e_build_new(tmp_path):
    run_cli("init", "--project", str(tmp_path))
    assert (tmp_path / "docs" / "sdf" / "state.json").exists()

    out = run_cli("status", "--project", str(tmp_path))
    assert "specify" in out

    out = run_cli("gate", "--step", "specify", "--project", str(tmp_path))
    assert "FAIL" in out  # no spec.md yet

    (tmp_path / "docs" / "sdf").mkdir(parents=True, exist_ok=True)
    (tmp_path / "docs" / "sdf" / "spec.md").write_text(
        "# Spec\n"
        "## Requirements\n"
        "## Non-functional (NFR-RES / NFR-SEC / NFR-COST)\n"
        "## Constraints\n"
        "## Deliverables\n"
        "## Priorities (MoSCoW)\n"
    )
    out = run_cli("gate", "--step", "specify", "--project", str(tmp_path))
    assert "FAIL" not in out

    run_cli("approve", "--step", "specify", "--who", "test", "--project", str(tmp_path))
    out = run_cli("next", "--project", str(tmp_path))
    assert "plan" in out


def test_run_task_advances(tmp_path):
    run_cli("init", "--project", str(tmp_path))
    out = run_cli("next", "--project", str(tmp_path))
    assert "research" in out
    run_cli("run-task", "--step", "specify", "--task", "research", "--project", str(tmp_path))
    out = run_cli("next", "--project", str(tmp_path))
    assert "write-spec" in out

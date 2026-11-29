"""CLI behaviour through flow.main(): exit codes, messages and state changes."""
import sys

import pytest
from helpers import PLAN_DOCS, SPECIFY_DOCS, write_docs

import flow
from flow import load_state, main


def run(project, *args):
    return main([*args[:1], "--project", str(project), *args[1:]])


def test_status_before_init_is_exit_2_without_traceback(tmp_path, capsys):
    assert run(tmp_path, "status") == 2
    err = capsys.readouterr().err
    assert "error:" in err and "Traceback" not in err


def test_project_defaults_to_the_current_directory(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["init"]) == 0
    assert main(["status"]) == 0
    assert (tmp_path / "docs" / "sdf" / "state.json").exists()


def test_init_twice_is_refused_then_forced(tmp_path):
    assert run(tmp_path, "init") == 0
    assert run(tmp_path, "init") == 2
    assert run(tmp_path, "init", "--force") == 0


def test_gate_exit_code_follows_the_result(tmp_path, capsys):
    run(tmp_path, "init")
    assert run(tmp_path, "gate", "--step", "specify") == 1
    assert "FAIL" in capsys.readouterr().out
    assert (tmp_path / "docs" / "sdf" / "gate-reports" / "G1.md").exists()


def _finish_specify(tmp_path):
    write_docs(tmp_path, SPECIFY_DOCS)
    for t in ("research", "write-spec", "clarify"):
        assert run(tmp_path, "run-task", "--step", "specify", "--task", t) == 0


def test_approve_is_refused_while_the_gate_fails(tmp_path, capsys):
    run(tmp_path, "init")
    assert run(tmp_path, "approve", "--step", "specify", "--who", "me", "--non-interactive") == 1
    assert "refused" in capsys.readouterr().out
    assert load_state(tmp_path)["steps"]["specify"]["status"] != "approved"


def test_approve_needs_a_human_terminal_or_the_explicit_flag(tmp_path, capsys):
    run(tmp_path, "init")
    _finish_specify(tmp_path)
    assert not sys.stdin.isatty()
    assert run(tmp_path, "approve", "--step", "specify", "--who", "me") == 2
    assert "human at a terminal" in capsys.readouterr().err
    assert run(tmp_path, "approve", "--step", "specify", "--who", "me", "--non-interactive") == 0
    st = load_state(tmp_path)["steps"]["specify"]
    assert st["status"] == "approved" and st["approved_via"] == "non-interactive"


def test_approve_with_a_terminal_but_no_input_is_an_error_not_a_traceback(tmp_path, monkeypatch, capsys):
    run(tmp_path, "init")
    _finish_specify(tmp_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)

    def eof(prompt=""):
        raise EOFError

    monkeypatch.setattr("builtins.input", eof)
    assert run(tmp_path, "approve", "--step", "specify", "--who", "me") == 2
    assert "no terminal input" in capsys.readouterr().err


def test_approve_interactive_asks_for_the_step_name(tmp_path, monkeypatch):
    run(tmp_path, "init")
    _finish_specify(tmp_path)
    monkeypatch.setattr(sys.stdin, "isatty", lambda: True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "wrong")
    assert run(tmp_path, "approve", "--step", "specify", "--who", "me") == 1
    monkeypatch.setattr("builtins.input", lambda prompt="": "specify")
    assert run(tmp_path, "approve", "--step", "specify", "--who", "me") == 0
    assert load_state(tmp_path)["steps"]["specify"]["approved_via"] == "interactive"


def test_approve_blank_who_is_an_error(tmp_path):
    run(tmp_path, "init")
    assert run(tmp_path, "approve", "--step", "specify", "--who", "  ", "--non-interactive") == 2


def test_run_task_errors_do_not_change_state(tmp_path, capsys):
    run(tmp_path, "init")
    assert run(tmp_path, "run-task", "--step", "plan", "--task", "design") == 2
    assert run(tmp_path, "run-task", "--step", "specify", "--task", "bogus") == 2
    assert load_state(tmp_path)["steps"]["specify"]["tasks_done"] == []


def test_next_explains_machine_tasks_and_the_gate(tmp_path, capsys):
    run(tmp_path, "init")
    _finish_specify(tmp_path)
    capsys.readouterr()
    run(tmp_path, "next")
    out = capsys.readouterr().out
    assert "all tasks of 'specify' are done" in out and "gate --step specify" in out


def test_waive_and_decide_write_decisions_md(tmp_path):
    run(tmp_path, "init")
    assert run(tmp_path, "decide", "--level", "D2", "--title", "use sqlite", "--why", "simple") == 0
    assert run(tmp_path, "decide", "--level", "D1", "--title", "price", "--why", "x") == 2  # needs --who
    assert run(tmp_path, "waive", "--step", "verify", "--item", "deps", "--reason", "offline", "--who", "ann") == 0
    text = (tmp_path / "docs" / "sdf" / "decisions.md").read_text(encoding="utf-8")
    assert "use sqlite" in text and "deps" in text
    assert len(load_state(tmp_path)["decisions"]) == 2


def test_reject_with_redo_and_reopen(tmp_path):
    run(tmp_path, "init")
    run(tmp_path, "run-task", "--step", "specify", "--task", "research")
    assert run(tmp_path, "reject", "--step", "specify", "--reason", "weak", "--redo", "research") == 0
    assert load_state(tmp_path)["steps"]["specify"]["tasks_done"] == []
    assert run(tmp_path, "reject", "--step", "specify", "--reason", "x", "--redo", "nope") == 2
    assert run(tmp_path, "reopen", "--step", "plan", "--reason", "scope change", "--who", "ann") == 0
    assert load_state(tmp_path)["steps"]["plan"]["status"] == "reopened"


def test_scope_command_records_files_and_patterns(tmp_path):
    run(tmp_path, "init", "--mode", "modify")
    assert run(tmp_path, "scope", "--files", "a.py,src/", "--ui-files", "ui.py",
               "--ui-pattern", "screens/*") == 0
    state = load_state(tmp_path)
    assert state["steps"]["implement"]["scope"] == ["a.py", "src/"]
    assert state["profile"]["ui_patterns"] == ["screens/*"]


def _to_implement(tmp_path, project_file=True):
    run(tmp_path, "init")
    for s in ("specify", "plan"):
        state = load_state(tmp_path)
        state["steps"][s]["status"] = "approved"
        flow.save_state(tmp_path, state)
    if project_file:
        (tmp_path / "app.py").write_text("print('hi')\n")


def test_run_tests_records_measured_evidence(tmp_path, capsys):
    _to_implement(tmp_path)
    assert run(tmp_path, "run-task", "--step", "implement", "--task", "implement-task") == 0
    rc = run(tmp_path, "run-tests", "--", sys.executable, "-c", "print('all good')")
    assert rc == 0
    report = (tmp_path / "docs" / "sdf" / "test-report.md").read_text(encoding="utf-8")
    assert "status: PASS" in report and "all good" in report and "duration_s:" in report
    run_info = load_state(tmp_path)["steps"]["implement"]["test_run"]
    assert run_info["exit_code"] == 0 and "run-tests" in load_state(tmp_path)["steps"]["implement"]["tasks_done"]
    assert "peak memory" in generate_report(tmp_path)


def generate_report(tmp_path):
    return flow.generate_gate_report(load_state(tmp_path), "implement")


def test_run_tests_failure_is_exit_1_and_blocks_the_gate(tmp_path):
    _to_implement(tmp_path)
    run(tmp_path, "run-task", "--step", "implement", "--task", "implement-task")
    assert run(tmp_path, "run-tests", "--", sys.executable, "-c", "raise SystemExit(3)") == 1
    fails = flow.run_gate(load_state(tmp_path), "implement")
    assert any("last test run failed (exit code 3)" in f for f in fails)


def test_run_tests_timeout_is_a_failure(tmp_path):
    _to_implement(tmp_path)
    run(tmp_path, "run-task", "--step", "implement", "--task", "implement-task")
    rc = run(tmp_path, "run-tests", "--timeout", "1", "--", sys.executable, "-c", "import time; time.sleep(30)")
    assert rc == 1
    assert "status: TIMEOUT" in (tmp_path / "docs" / "sdf" / "test-report.md").read_text(encoding="utf-8")


def test_run_tests_input_errors(tmp_path, capsys):
    _to_implement(tmp_path)
    assert run(tmp_path, "run-tests", "--", "true") == 2                      # implement-task not done
    run(tmp_path, "run-task", "--step", "implement", "--task", "implement-task")
    assert run(tmp_path, "run-tests") == 2                                     # no command
    assert run(tmp_path, "run-tests", "--", "definitely-not-a-real-command-xyz") == 2


def test_run_tests_outside_the_implement_step_is_refused(tmp_path):
    run(tmp_path, "init")
    assert run(tmp_path, "run-tests", "--", sys.executable, "-c", "pass") == 2


def _to_verify(tmp_path):
    run(tmp_path, "init")
    state = load_state(tmp_path)
    for s in ("specify", "plan", "implement"):
        state["steps"][s]["status"] = "approved"
    flow.save_state(tmp_path, state)


def test_security_scan_clean_and_with_a_secret(tmp_path):
    _to_verify(tmp_path)
    (tmp_path / "app.py").write_text("print('hi')\n")
    assert run(tmp_path, "security-scan") == 0
    assert (tmp_path / "docs" / "sdf" / "security-scan.md").exists()
    scan = load_state(tmp_path)["steps"]["verify"]["security_scan"]
    assert scan["secret_findings"] == 0 and "security-scan" in load_state(tmp_path)["steps"]["verify"]["tasks_done"]

    (tmp_path / "leak.py").write_text('key = "' + "AKIA" + "ABCDEFGHIJKLMNOP" + '"\n')
    assert run(tmp_path, "security-scan") == 1
    text = (tmp_path / "docs" / "sdf" / "security-scan.md").read_text(encoding="utf-8")
    assert "leak.py:1" in text and "ABCDEFGHIJKLMNOP" not in text  # redacted


def test_security_scan_outside_the_verify_step_is_refused(tmp_path):
    run(tmp_path, "init")
    assert run(tmp_path, "security-scan") == 2


def test_full_machine_gate_for_plan_via_cli(tmp_path):
    run(tmp_path, "init")
    state = load_state(tmp_path)
    state["steps"]["specify"]["status"] = "approved"
    flow.save_state(tmp_path, state)
    write_docs(tmp_path, {"spec.md": SPECIFY_DOCS["spec.md"], **PLAN_DOCS})
    for t in ("design", "breakdown-tasks", "verify-plan"):
        assert run(tmp_path, "run-task", "--step", "plan", "--task", t) == 0
    assert run(tmp_path, "gate", "--step", "plan") == 0


def test_status_reports_integrity_warning(tmp_path, capsys):
    run(tmp_path, "init")
    state = load_state(tmp_path)
    state["flow_sha256"] = "1" * 64
    flow.save_state(tmp_path, state)
    capsys.readouterr()
    run(tmp_path, "status")
    assert "WARN [integrity]" in capsys.readouterr().out


def test_unknown_command_is_a_usage_error():
    with pytest.raises(SystemExit) as exc:
        main(["frobnicate"])
    assert exc.value.code == 2

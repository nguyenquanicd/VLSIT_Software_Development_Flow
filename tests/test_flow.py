import json

import pytest
from helpers import (PLAN_DOCS, SPEC, SPECIFY_DOCS, TASKS, USER_GUIDE, VERIFY_DOCS, write_docs,
                     write_sdf)

import flow
from flow import (FlowError, add_decision, add_waiver, approve, check_approvable, detect_mode,
                  generate_gate_report, init, load_state, mark_task_done, minimal_change_gate,
                  next_step, next_task, reject, reopen, run_gate, run_task, save_state,
                  set_scope, verify_deliverables)


# ---------------------------------------------------------------- init, mode, state

def test_init_detects_build_new(tmp_path):
    assert init(tmp_path, None)["mode"] == "build-new"


def test_init_detects_modify(tmp_path):
    (tmp_path / "main.py").write_text("x = 1")
    assert init(tmp_path, None)["mode"] == "modify"


def test_init_respects_explicit_mode(tmp_path):
    assert init(tmp_path, "modify")["mode"] == "modify"


@pytest.mark.parametrize("name", [
    "app.ps1", "index.html", "style.css", "query.sql", "App.vue", "main.dart", "build.gradle",
    "Makefile", "app.lua", "run.bat", "main.scala", "Program.fs", "script.R", "main.zig",
    "app.ex", "main.v", "top.sv", "data.json", "src/main.rs",
])
def test_detect_mode_is_language_independent(tmp_path, name):
    p = tmp_path / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x")
    assert detect_mode(tmp_path) == "modify"


def test_detect_mode_ignores_docs_licence_vcs_and_tool_folders(tmp_path):
    for rel in ("README.md", "LICENSE", "NOTICE", ".gitignore", "CHANGELOG.md", "docs/notes.txt",
                ".git/HEAD", ".claude/skills/x/SKILL.md", ".sdf/flow.py", "node_modules/a/b.js",
                "docs/sdf/state.json"):
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text("x")
    assert detect_mode(tmp_path) == "build-new"


def test_init_refuses_to_overwrite_and_force_backs_up(tmp_path):
    init(tmp_path, None)
    with pytest.raises(FlowError, match="already exists"):
        init(tmp_path, None)
    state = init(tmp_path, None, force=True)
    assert state["steps"]["specify"]["status"] == "not_started"
    backups = list((tmp_path / "docs" / "sdf").glob("state.json.bak-*"))
    assert len(backups) == 1


def test_state_roundtrip(tmp_path):
    state = init(tmp_path, None)
    save_state(tmp_path, state)
    assert load_state(tmp_path) == state


def test_load_state_before_init_is_a_friendly_error(tmp_path):
    with pytest.raises(FlowError, match="init"):
        load_state(tmp_path)


def test_load_state_uses_the_given_project_not_the_stored_path(tmp_path):
    state = init(tmp_path, None)
    state["project_dir"] = "Z:/somewhere/else"
    save_state(tmp_path, state)
    assert load_state(tmp_path)["project_dir"] == str(tmp_path.resolve())


def test_init_seeds_mandatory_deliverables(tmp_path):
    state = init(tmp_path, None)
    names = [d["name"] for d in state["deliverables"]]
    assert "USER_GUIDE.md" in names and "README.md" in names
    ug = next(d for d in state["deliverables"] if d["name"] == "USER_GUIDE.md")
    assert "Usage" in ug["sections"]


def test_integrity_warning_when_flow_changed(state):
    assert flow.integrity_warnings(state) == []
    state["flow_sha256"] = "0" * 64
    assert flow.integrity_warnings(state)


# ---------------------------------------------------------------- tasks and order

def test_next_step_returns_first_unapproved(state):
    assert next_step(state) == "specify"


def test_next_task_order(state):
    assert next_task(state) == ("specify", "research")
    mark_task_done(state, "specify", "research")
    assert next_task(state) == ("specify", "write-spec")  # analyze-codebase skipped in build-new


def test_mode_only_task_runs_in_modify(state_modify):
    assert next_task(state_modify) == ("specify", "research")
    mark_task_done(state_modify, "specify", "research")
    assert next_task(state_modify) == ("specify", "analyze-codebase")


def test_gate_tasks_are_never_the_next_task(state):
    for s in ("specify", "plan", "implement"):
        state["steps"][s]["status"] = "approved"
    for t in ("trace", "synthesize-issues", "review", "run-verify-plan", "security-scan"):
        mark_task_done(state, "verify", t)
    assert next_task(state) is None


def test_run_task_marks_done_and_sets_in_progress(state):
    run_task(state, "specify", "research")
    assert "research" in state["steps"]["specify"]["tasks_done"]
    assert state["steps"]["specify"]["status"] == "in_progress"


def test_run_task_is_idempotent(state):
    run_task(state, "specify", "research")
    run_task(state, "specify", "research")
    assert state["steps"]["specify"]["tasks_done"] == ["research"]


@pytest.mark.parametrize("step,task,message", [
    ("plan", "design", "not the current step"),
    ("specify", "bogus", "not a task"),
    ("specify", "analyze-codebase", "not a task"),   # build-new has no such task
    ("specify", "clarify", "in order"),
])
def test_run_task_rejects_bad_requests(state, step, task, message):
    with pytest.raises(FlowError, match=message):
        run_task(state, step, task)


def test_run_task_refuses_machine_and_gate_tasks(state):
    for s in ("specify", "plan"):
        state["steps"][s]["status"] = "approved"
    with pytest.raises(FlowError, match="done by flow.py"):
        run_task(state, "implement", "run-tests")
    state["steps"]["implement"]["status"] = "approved"
    with pytest.raises(FlowError, match="satisfied by the gate"):
        run_task(state, "verify", "gate-report")


# ---------------------------------------------------------------- draft / entry gates

def test_gate_entry_blocks_unapproved(tmp_path, state):
    assert any("earlier step" in f for f in run_gate(state, "plan"))


def test_gate_draft_missing_file(tmp_path, state):
    fails = run_gate(state, "specify")
    assert any("missing" in f and "spec.md" in f for f in fails)


def test_gate_draft_todo_marker(tmp_path, state):
    write_sdf(tmp_path, "spec.md", "# Spec\nTODO(sdf)\n")
    assert any("TODO" in f for f in run_gate(state, "specify"))


def test_gate_reports_pending_tasks(state):
    assert any("[tasks]" in f and "research" in f for f in run_gate(state, "specify"))


def test_gate_rejects_a_spec_with_empty_sections(tmp_path, state):
    write_docs(tmp_path, SPECIFY_DOCS)
    write_sdf(tmp_path, "spec.md", "# s\n")
    fails = run_gate(state, "specify")
    assert any("missing section 'Requirements'" in f for f in fails)


def test_gate_rejects_a_heading_without_body(tmp_path, state):
    write_docs(tmp_path, SPECIFY_DOCS)
    write_sdf(tmp_path, "spec.md", SPEC.replace("- runs offline\n", ""))
    assert any("section 'Constraints' is empty" in f for f in run_gate(state, "specify"))


def test_gate_requires_requirement_ids_and_nfrs(tmp_path, state):
    write_docs(tmp_path, SPECIFY_DOCS)
    write_sdf(tmp_path, "spec.md", SPEC.replace("REQ-001", "R1").replace("NFR-SEC-1", "SEC"))
    fails = run_gate(state, "specify")
    assert any("no requirement id" in f for f in fails)
    assert any("NFR-SEC" in f for f in fails)


def test_specify_gate_passes_with_good_documents(tmp_path, state):
    write_docs(tmp_path, SPECIFY_DOCS)
    for t in ("research", "write-spec", "clarify"):
        mark_task_done(state, "specify", t)
    assert run_gate(state, "specify") == []


def test_modify_specify_also_needs_the_analysis(tmp_path, state_modify):
    write_docs(tmp_path, SPECIFY_DOCS)
    assert any("analysis.md" in f for f in run_gate(state_modify, "specify"))


def test_plan_gate_requires_a_task_for_every_requirement(tmp_path, state):
    state["steps"]["specify"]["status"] = "approved"
    write_docs(tmp_path, PLAN_DOCS)
    write_sdf(tmp_path, "spec.md", SPEC + "- REQ-002 another\n")
    for t in ("design", "breakdown-tasks", "verify-plan"):
        mark_task_done(state, "plan", t)
    fails = run_gate(state, "plan")
    assert any("REQ-002 has no task" in f for f in fails)
    write_sdf(tmp_path, "tasks.md", TASKS + "- T2 REQ-002 test_two\n")
    assert run_gate(state, "plan") == []


# ---------------------------------------------------------------- evidence and waivers

def test_not_measured_needs_a_waiver_naming_the_file(tmp_path, state):
    state["steps"]["specify"]["status"] = "approved"
    write_docs(tmp_path, PLAN_DOCS)
    write_sdf(tmp_path, "spec.md", SPEC)
    write_sdf(tmp_path, "verify-plan.md", PLAN_DOCS["verify-plan.md"] + "- RAM: NOT MEASURED\n")
    for t in ("design", "breakdown-tasks", "verify-plan"):
        mark_task_done(state, "plan", t)
    assert any("NOT MEASURED without a waiver" in f for f in run_gate(state, "plan"))
    other = add_waiver(state, "plan", "plan.md", "unrelated", "alice")
    assert any("NOT MEASURED" in f for f in run_gate(other, "plan"))
    waived = add_waiver(state, "plan", "verify-plan.md", "no tool", "alice")
    assert run_gate(waived, "plan") == []


def test_decisions_are_rendered(state):
    state = add_decision(state, "D2", "use sqlite", "no server needed")
    state = add_waiver(state, "verify", "deps", "offline", "bob")
    text = flow.render_decisions(state)
    assert "[D2] use sqlite" in text and "[waiver:verify] deps" in text


# ---------------------------------------------------------------- approve / reject / reopen

def test_approve_records_who_when(state):
    state2 = approve(state, "specify", "alice")
    st = state2["steps"]["specify"]
    assert st["status"] == "approved" and st["approved_by"] == "alice" and st["approved_at"]
    assert state["steps"]["specify"]["status"] == "not_started"  # input not mutated


def test_check_approvable_refuses_failing_gate_and_double_approval(state):
    assert check_approvable(state, "specify")
    approved = approve(state, "specify", "a")
    assert any("already approved" in f for f in check_approvable(approved, "specify"))
    assert check_approvable(state, "verify")  # earlier steps not approved


def test_reject_sets_awaiting_and_can_redo_tasks(state):
    mark_task_done(state, "specify", "research")
    state2 = reject(state, "specify", "add acceptance", redo=["research"])
    assert state2["steps"]["specify"]["status"] == "awaiting_user"
    assert state2["steps"]["specify"]["tasks_done"] == []


def test_reopen_resets_the_step_and_every_later_step(state):
    for s in flow.STEPS:
        state["steps"][s]["status"] = "approved"
        state["steps"][s]["tasks_done"] = ["x"]
    new = reopen(state, "plan", "requirement changed", "alice")
    assert new["steps"]["specify"]["status"] == "approved"
    for s in ("plan", "implement", "verify"):
        assert new["steps"][s]["status"] == "reopened" and new["steps"][s]["tasks_done"] == []
    assert next_step(new) == "plan"
    assert new["decisions"][-1]["type"] == "reopen"


def test_report_has_required_sections(state):
    md = generate_gate_report(state, "specify")
    for h in ("## Results", "## Issues", "## Test cases", "## Traceability", "## NFR evidence",
              "## Waivers and decisions", "## Approvals"):
        assert h in md


def test_report_lists_the_approval_channel(state):
    md = generate_gate_report(approve(state, "specify", "alice", via="non-interactive"), "plan")
    assert "approved by alice" in md and "non-interactive" in md


# ---------------------------------------------------------------- modify track: minimal change

def _scope(state, files, ui=()):
    state["steps"]["implement"]["scope"] = list(files)
    state["steps"]["implement"]["ui_changes_approved"] = list(ui)


def test_minimal_change_blocks_out_of_scope_new_file(state_modify, tmp_path):
    _scope(state_modify, ["src/app.py"])
    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src" / "app.py").write_text("x=1")
    (tmp_path / "src" / "unrelated.py").write_text("y=2")
    fails = minimal_change_gate(state_modify, tmp_path)
    assert any("unrelated.py" in f for f in fails)
    assert not any("src/app.py" in f for f in fails)


def test_minimal_change_ignores_untouched_existing_files(tmp_path):
    (tmp_path / "a.py").write_text("a")
    (tmp_path / "b.py").write_text("b")
    state = init(tmp_path, "modify")
    _scope(state, ["a.py"])
    assert minimal_change_gate(state, tmp_path) == []
    (tmp_path / "a.py").write_text("a2")
    assert minimal_change_gate(state, tmp_path) == []
    (tmp_path / "b.py").write_text("b2")
    assert any("b.py (modified)" in f for f in minimal_change_gate(state, tmp_path))


def test_minimal_change_flags_deleted_files(tmp_path):
    (tmp_path / "a.py").write_text("a")
    state = init(tmp_path, "modify")
    _scope(state, [])
    (tmp_path / "a.py").unlink()
    assert any("a.py (deleted)" in f for f in minimal_change_gate(state, tmp_path))


def test_minimal_change_scope_accepts_dir_prefix_and_glob(tmp_path):
    state = init(tmp_path, "modify")
    for rel in ("src/core/x.py", "src/core/y.py", "tools/z.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("1")
    _scope(state, ["src/core/", "tools/*.py"])
    assert minimal_change_gate(state, tmp_path) == []


def test_minimal_change_ignores_the_flow_record_and_tool_folders(state_modify, tmp_path):
    write_sdf(tmp_path, "spec.md", "x")
    for rel in (".claude/skills/a/SKILL.md", ".sdf/flow.py"):
        (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / rel).write_text("x")
    _scope(state_modify, [])
    assert minimal_change_gate(state_modify, tmp_path) == []


def test_minimal_change_blocks_ui_not_approved(state_modify, tmp_path):
    _scope(state_modify, ["src/ui.py"])
    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src" / "ui.py").write_text("u=1")
    assert any("UI" in f for f in minimal_change_gate(state_modify, tmp_path))
    _scope(state_modify, ["src/ui.py"], ["src/ui.py"])
    assert minimal_change_gate(state_modify, tmp_path) == []


@pytest.mark.parametrize("rel,is_ui", [
    ("src/ui.py", True), ("web/App.tsx", True), ("pages/index.html", True), ("style.css", True),
    ("src/components/Button.py", True), ("src/login_view.py", True),
    ("build.py", False), ("guide.py", False), ("suite.py", False), ("src/quiz.py", False),
])
def test_ui_detection_has_no_substring_false_positives(state, rel, is_ui):
    assert flow._is_ui(rel, state) is is_ui


def test_extra_ui_patterns_are_honoured(state):
    state = set_scope(state, [], [], ["legacy_screens/*"])
    assert flow._is_ui("legacy_screens/home.py", state)


def test_set_scope_records(state_modify):
    state2 = set_scope(state_modify, ["src/app.py"], ["src/ui.py"])
    assert state2["steps"]["implement"]["scope"] == ["src/app.py"]
    assert state2["steps"]["implement"]["ui_changes_approved"] == ["src/ui.py"]


def test_missing_baseline_is_reported_by_the_gate(state_modify, tmp_path):
    (tmp_path / "docs" / "sdf" / "baseline.json").unlink()
    assert any("baseline" in f for f in minimal_change_gate(state_modify, tmp_path))


# ---------------------------------------------------------------- implement and verify gates

def test_implement_gate_needs_a_passing_test_run(tmp_path, state):
    for s in ("specify", "plan"):
        state["steps"][s]["status"] = "approved"
    (tmp_path / "app.py").write_text("x")
    write_sdf(tmp_path, "test-report.md", "# Test report\nok\n")
    for t in ("implement-task", "run-tests"):
        mark_task_done(state, "implement", t)
    assert any("never run" in f for f in run_gate(state, "implement"))
    state["steps"]["implement"]["test_run"] = {"exit_code": 1}
    assert any("failed" in f for f in run_gate(state, "implement"))
    state["steps"]["implement"]["test_run"] = {"exit_code": 0}
    assert run_gate(state, "implement") == []
    state["steps"]["implement"]["test_run"] = {"exit_code": 1}
    assert run_gate(add_waiver(state, "implement", "tests", "no suite yet", "bob"), "implement") == []


def test_implement_gate_needs_project_files(tmp_path, state):
    for s in ("specify", "plan"):
        state["steps"][s]["status"] = "approved"
    write_sdf(tmp_path, "test-report.md", "# Test report\nok\n")
    state["steps"]["implement"]["test_run"] = {"exit_code": 0}
    for t in ("implement-task", "run-tests"):
        mark_task_done(state, "implement", t)
    assert any("no files besides documentation" in f for f in run_gate(state, "implement"))


def test_verify_gate_requires_evidence(state):
    for s in ("specify", "plan", "implement"):
        state["steps"][s]["status"] = "approved"
    fails = run_gate(state, "verify")
    assert any("traceability.md" in f for f in fails)
    assert any("issues.md" in f for f in fails)
    assert any("security scan not run" in f for f in fails)


def _verify_ready(tmp_path, state):
    for s in ("specify", "plan", "implement"):
        state["steps"][s]["status"] = "approved"
    write_docs(tmp_path, {"spec.md": SPEC, **VERIFY_DOCS, "security-scan.md": "# Security scan\nclean\n"})
    (tmp_path / "USER_GUIDE.md").write_text(USER_GUIDE)
    (tmp_path / "README.md").write_text("# App\n")
    for t in ("trace", "synthesize-issues", "review", "run-verify-plan", "security-scan"):
        mark_task_done(state, "verify", t)
    state["steps"]["verify"]["security_scan"] = {
        "secret_findings": 0, "dep_findings": 0, "dep_errors": 0, "dep_not_audited": 0}


def test_verify_gate_passes_when_everything_is_in_place(tmp_path, state):
    _verify_ready(tmp_path, state)
    assert run_gate(state, "verify") == []


def test_verify_gate_checks_traceability_covers_every_requirement(tmp_path, state):
    _verify_ready(tmp_path, state)
    write_sdf(tmp_path, "spec.md", SPEC + "- REQ-009 extra\n")
    assert any("REQ-009 is missing from traceability.md" in f for f in run_gate(state, "verify"))


def test_verify_gate_security_findings_and_waivers(tmp_path, state):
    _verify_ready(tmp_path, state)
    state["steps"]["verify"]["security_scan"].update(secret_findings=2, dep_not_audited=1)
    fails = run_gate(state, "verify")
    assert any("2 secret finding" in f for f in fails)
    assert any("dependency audit not clean" in f for f in fails)
    state = add_waiver(add_waiver(state, "verify", "secrets", "test fixtures", "a"), "verify", "deps", "offline", "a")
    assert run_gate(state, "verify") == []


# ---------------------------------------------------------------- deliverables

def test_deliverables_requires_user_guide(tmp_path, state):
    state["deliverables"] = [{"name": "USER_GUIDE.md", "path": "USER_GUIDE.md", "required": True}]
    assert any("USER_GUIDE.md" in f for f in verify_deliverables(state, tmp_path))


def test_deliverables_checks_sections(tmp_path, state):
    (tmp_path / "USER_GUIDE.md").write_text("# Guide\n## Description\nx\n## Installation\ny\n")
    fails = verify_deliverables(state, tmp_path)
    assert any("Usage" in f for f in fails)
    assert any("System requirements + Installation" in f for f in fails)


def test_deliverables_rejects_empty_sections_and_todo(tmp_path, state):
    (tmp_path / "README.md").write_text("# App\n")
    (tmp_path / "USER_GUIDE.md").write_text(USER_GUIDE.replace("Run it.", "").replace("None.", "TODO(sdf)"))
    fails = verify_deliverables(state, tmp_path)
    assert any("section 'Usage' is empty" in f for f in fails)
    assert any("TODO(sdf)" in f for f in fails)


def test_deliverables_pass(tmp_path, state):
    (tmp_path / "README.md").write_text("# App\n")
    (tmp_path / "USER_GUIDE.md").write_text(USER_GUIDE)
    assert verify_deliverables(state, tmp_path) == []


def test_state_file_is_valid_json_after_save(tmp_path, state):
    save_state(tmp_path, state)
    data = json.loads((tmp_path / "docs" / "sdf" / "state.json").read_text(encoding="utf-8"))
    assert data["version"] == 2

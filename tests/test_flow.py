from flow import (
    approve,
    detect_mode,
    generate_gate_report,
    init,
    load_state,
    mark_task_done,
    minimal_change_gate,
    next_step,
    next_task,
    reject,
    run_gate,
    save_state,
    set_scope,
    verify_deliverables,
)


def write_output(project_dir, filename, content):
    p = project_dir / "docs" / "sdf" / filename
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(content, encoding="utf-8")
    return p


def test_init_detects_build_new(tmp_path):
    state = init(tmp_path, None)
    assert state["mode"] == "build-new"


def test_init_detects_modify(tmp_path):
    (tmp_path / "main.py").write_text("x = 1")
    state = init(tmp_path, None)
    assert state["mode"] == "modify"


def test_init_respects_explicit_mode(tmp_path):
    state = init(tmp_path, "modify")
    assert state["mode"] == "modify"


def test_state_roundtrip(tmp_path):
    state = init(tmp_path, None)
    save_state(tmp_path, state)
    assert load_state(tmp_path) == state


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


def test_gate_entry_blocks_unapproved(tmp_path, state):
    fails = run_gate(state, "plan")
    assert any("earlier step" in f for f in fails)


def test_gate_draft_missing_file(tmp_path, state):
    mark_task_done(state, "specify", "research")
    mark_task_done(state, "specify", "write-spec")
    fails = run_gate(state, "specify")
    assert any("missing" in f and "spec.md" in f for f in fails)


def test_gate_draft_todo_marker(tmp_path, state):
    write_output(tmp_path, "spec.md", "# Spec\nTODO(sdf)\n")
    fails = run_gate(state, "specify")
    assert any("TODO" in f for f in fails)


def test_approve_records_who_when(state):
    state2 = approve(state, "specify", "alice")
    assert state2["steps"]["specify"]["status"] == "approved"
    assert state2["steps"]["specify"]["approved_by"] == "alice"


def test_reject_sets_awaiting(state):
    state2 = reject(state, "specify", "add acceptance")
    assert state2["steps"]["specify"]["status"] == "awaiting_user"


def test_report_has_five_sections(state):
    md = generate_gate_report(state, "specify")
    for h in ("## Results", "## Issues", "## Test cases", "## Traceability", "## NFR evidence"):
        assert h in md


def test_minimal_change_blocks_out_of_scope(state_modify, tmp_path):
    state_modify["steps"]["implement"]["scope"] = ["src/app.py"]
    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src" / "app.py").write_text("x=1")
    (tmp_path / "src" / "unrelated.py").write_text("y=2")
    fails = minimal_change_gate(state_modify, tmp_path)
    assert any("unrelated.py" in f for f in fails)


def test_minimal_change_blocks_ui_not_approved(state_modify, tmp_path):
    state_modify["steps"]["implement"]["scope"] = ["src/ui.py"]
    state_modify["steps"]["implement"]["ui_changes_approved"] = []
    (tmp_path / "src").mkdir(parents=True, exist_ok=True)
    (tmp_path / "src" / "ui.py").write_text("u=1")
    fails = minimal_change_gate(state_modify, tmp_path)
    assert any("UI" in f for f in fails)


def test_deliverables_requires_user_guide(tmp_path, state):
    state["deliverables"] = [{"name": "USER_GUIDE.md", "path": "USER_GUIDE.md", "required": True}]
    fails = verify_deliverables(state, tmp_path)
    assert any("USER_GUIDE.md" in f for f in fails)


def test_deliverables_checks_sections(tmp_path, state):
    (tmp_path / "USER_GUIDE.md").write_text("# Guide\n## Description\n## Installation\n")
    state["deliverables"] = [{
        "name": "USER_GUIDE.md",
        "path": "USER_GUIDE.md",
        "required": True,
        "sections": ["Description", "System requirements + Installation", "Usage",
                     "Configuration", "FAQ / Troubleshooting", "Uninstall"],
    }]
    fails = verify_deliverables(state, tmp_path)
    assert any("Usage" in f for f in fails)


def test_init_seeds_mandatory_deliverables(tmp_path):
    state = init(tmp_path, None)
    names = [d["name"] for d in state["deliverables"]]
    assert "USER_GUIDE.md" in names and "README.md" in names
    ug = next(d for d in state["deliverables"] if d["name"] == "USER_GUIDE.md")
    assert "Usage" in ug["sections"]


def test_set_scope_records(state_modify):
    state2 = set_scope(state_modify, ["src/app.py"], ["src/ui.py"])
    assert state2["steps"]["implement"]["scope"] == ["src/app.py"]
    assert state2["steps"]["implement"]["ui_changes_approved"] == ["src/ui.py"]


def test_verify_gate_requires_evidence(state):
    for s in ("specify", "plan", "implement"):
        state["steps"][s]["status"] = "approved"
    fails = run_gate(state, "verify")
    assert any("traceability.md" in f for f in fails)
    assert any("issues.md" in f for f in fails)

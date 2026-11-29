from flow import (
    detect_mode,
    init,
    load_state,
    mark_task_done,
    next_step,
    next_task,
    run_gate,
    save_state,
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

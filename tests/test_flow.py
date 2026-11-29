from flow import (
    detect_mode,
    init,
    load_state,
    mark_task_done,
    next_step,
    next_task,
    save_state,
)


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

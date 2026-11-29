from flow import detect_mode, init, load_state, save_state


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

import pytest

from flow import init


@pytest.fixture
def state(tmp_path):
    """Fresh build-new project state."""
    return init(tmp_path, None)


@pytest.fixture
def state_modify(tmp_path):
    """Fresh modify project state."""
    return init(tmp_path, "modify")

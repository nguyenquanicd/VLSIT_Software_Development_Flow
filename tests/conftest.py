import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:  # also works with a bare `pytest`
    sys.path.insert(0, str(ROOT))

from flow import init  # noqa: E402


@pytest.fixture
def state(tmp_path):
    """Fresh build-new project state."""
    return init(tmp_path, None)


@pytest.fixture
def state_modify(tmp_path):
    """Fresh modify project state (baseline taken on the empty folder)."""
    return init(tmp_path, "modify")

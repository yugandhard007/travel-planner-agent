import os
import tempfile

import pytest

os.environ.setdefault("TP_STATE_DIR", tempfile.mkdtemp(prefix="tp-test-"))

from travel_planner.db import DestinationStore  # noqa: E402
from travel_planner.memory import Memory  # noqa: E402
from travel_planner.rag import GuideIndex  # noqa: E402
from travel_planner.tools import Toolbox  # noqa: E402


@pytest.fixture(scope="session")
def store():
    return DestinationStore()


@pytest.fixture(scope="session")
def index():
    return GuideIndex()


@pytest.fixture()
def memory(tmp_path):
    return Memory("test", db_path=tmp_path / "m.db")


@pytest.fixture()
def toolbox(store, index, memory):
    return Toolbox(store, index, memory)

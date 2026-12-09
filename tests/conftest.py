import os

import pytest

from tests.server import TestServer


@pytest.fixture(scope="session")
def server():
    srv = TestServer().start()
    yield srv
    srv.stop()


@pytest.fixture(autouse=True)
def tdm_home(tmp_path, monkeypatch):
    home = tmp_path / "tdm_home"
    home.mkdir()
    monkeypatch.setenv("TDM_HOME", str(home))
    return home


@pytest.fixture(autouse=True)
def _offscreen_qt():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

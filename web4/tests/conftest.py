import pathlib
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "web4"))

from server.platform import Platform  # noqa: E402


@pytest.fixture(scope="session")
def platform():
    return Platform()


@pytest.fixture()
def fresh():
    return Platform()


@pytest.fixture()
def api(platform):
    def call(method, path, body=None):
        return platform.handle(method, path, body or {})
    return call

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from helpers import add_demo_attempts  # noqa: E402


@pytest.fixture
def db_path(tmp_path):
    return str(tmp_path / 'test.sqlite')


@pytest.fixture
def app(db_path, monkeypatch):
    import app as legacy
    monkeypatch.setattr(legacy, 'DATABASE', db_path)
    legacy.init_db()
    legacy.seed_db()
    legacy.init_db()  # second pass derives class enrolments, as a real restart did
    add_demo_attempts(db_path)
    legacy.app.config['TESTING'] = True
    return legacy.app


@pytest.fixture
def client(app):
    return app.test_client()

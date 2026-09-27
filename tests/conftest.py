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
def app(db_path):
    from udl import create_app
    from udl.demo import seed_demo
    application = create_app(db_path, create_if_missing=True)
    seed_demo(db_path)
    add_demo_attempts(db_path)
    application.config['TESTING'] = True
    return application


@pytest.fixture
def client(app):
    return app.test_client()

import os

from udl import create_app


def test_app_refuses_database_inside_onedrive(tmp_path, monkeypatch):
    od = tmp_path / 'OneDrive - School'
    od.mkdir()
    monkeypatch.setenv('OneDriveCommercial', str(od))
    db_file = od / 'udl.sqlite'
    client = create_app(str(db_file)).test_client()
    resp = client.get('/')
    assert resp.status_code == 503
    assert 'OneDrive' in resp.get_data(as_text=True)
    assert client.get('/settings').status_code == 503
    assert not os.path.exists(db_file)


def test_missing_database_asks_before_creating(tmp_path):
    db_file = tmp_path / 'udl.sqlite'
    client = create_app(str(db_file)).test_client()
    resp = client.get('/')
    assert resp.status_code == 503
    text = resp.get_data(as_text=True)
    assert 'No database found' in text and str(db_file) in text
    assert not os.path.exists(db_file)

    resp = client.post('/setup/create-database')
    assert resp.status_code == 302
    assert os.path.exists(db_file)
    assert client.get('/').status_code == 200


def test_create_if_missing_skips_the_question(tmp_path):
    db_file = tmp_path / 'udl.sqlite'
    client = create_app(str(db_file), create_if_missing=True).test_client()
    assert os.path.exists(db_file)
    assert client.get('/').status_code == 200


def test_create_endpoint_does_nothing_when_database_exists(client):
    assert client.post('/setup/create-database').status_code == 404


def test_startup_upgrade_failure_shows_friendly_page(tmp_path, monkeypatch):
    import sqlite3
    import udl.db

    def locked(*args, **kwargs):
        raise sqlite3.OperationalError('database is locked')
    monkeypatch.setattr(udl.db, 'migrate', locked)
    db_file = tmp_path / 'udl.sqlite'
    db_file.write_bytes(b'')
    resp = create_app(str(db_file)).test_client().get('/')
    assert resp.status_code == 503
    assert 'could not be opened' in resp.get_data(as_text=True)

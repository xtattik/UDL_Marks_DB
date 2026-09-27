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

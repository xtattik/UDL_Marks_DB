import sqlite3
import threading
import time

import pytest

from helpers import q
from udl.db import connect, get_db_connection


def test_connection_uses_network_safe_settings(app):
    with app.app_context():
        conn = get_db_connection()
        try:
            assert conn.execute('PRAGMA journal_mode').fetchone()[0] == 'delete'
            assert conn.execute('PRAGMA synchronous').fetchone()[0] == 2  # FULL
            assert conn.execute('PRAGMA foreign_keys').fetchone()[0] == 1
            assert conn.execute('PRAGMA busy_timeout').fetchone()[0] == 10000
        finally:
            conn.close()


def test_second_writer_waits_for_first_then_succeeds(app, db_path):
    locked = threading.Event()

    def hold_write_lock():
        blocker = connect(db_path)
        blocker.execute("INSERT INTO subjects (subject_name) VALUES ('Blocker')")
        locked.set()
        time.sleep(0.3)
        blocker.commit()
        blocker.close()

    t = threading.Thread(target=hold_write_lock)
    t.start()
    assert locked.wait(2)
    writer = connect(db_path, busy_timeout_ms=5000)
    writer.execute("INSERT INTO subjects (subject_name) VALUES ('Waiter')")
    writer.commit()
    writer.close()
    t.join()
    names = {r[0] for r in q(db_path, "SELECT subject_name FROM subjects")}
    assert {'Blocker', 'Waiter'} <= names


def test_writer_gives_up_after_busy_timeout(app, db_path):
    blocker = connect(db_path)
    blocker.execute("INSERT INTO subjects (subject_name) VALUES ('Blocker')")
    writer = connect(db_path, busy_timeout_ms=100)
    try:
        with pytest.raises(sqlite3.OperationalError, match='locked'):
            writer.execute("INSERT INTO subjects (subject_name) VALUES ('Too late')")
    finally:
        writer.close()
        blocker.rollback()
        blocker.close()


def test_locked_database_shows_not_saved_page(app, client, db_path):
    app.config['DB_BUSY_TIMEOUT_MS'] = 100
    blocker = connect(db_path)
    blocker.execute("INSERT INTO subjects (subject_name) VALUES ('Blocker')")
    try:
        resp = client.post('/settings/subjects', data={'subject_name': 'Drama'})
    finally:
        blocker.rollback()
        blocker.close()
    assert resp.status_code == 503
    assert 'not saved' in resp.get_data(as_text=True)
    assert q(db_path, "SELECT COUNT(*) FROM subjects WHERE subject_name = 'Drama'") == [(0,)]


def test_invalid_single_entry_shows_friendly_error(client):
    resp = client.post('/marks/new', data={'assessment_title': 'No student', 'outcome_ids': '1'})
    assert resp.status_code == 400
    text = resp.get_data(as_text=True)
    assert 'Marks not saved' in text
    assert "the &#39;student_id&#39; field was missing" in text
    assert 'Traceback' not in text


def test_unexpected_error_shows_generic_page(app, client, monkeypatch):
    app.config['PROPAGATE_EXCEPTIONS'] = False
    import udl.analytics

    def boom(*args, **kwargs):
        raise RuntimeError('kaboom')
    monkeypatch.setattr(udl.analytics, 'all_classes', boom)
    resp = client.get('/')
    assert resp.status_code == 500
    text = resp.get_data(as_text=True)
    assert 'Something went wrong' in text
    assert 'kaboom' not in text


def test_request_that_crashes_mid_write_releases_the_lock(app, client, db_path):
    import udl.db
    kept = []

    def crashing_view():
        conn = udl.db.get_db_connection()
        kept.append(conn)  # like the debugger keeping the failed frame (and conn) alive
        conn.execute("INSERT INTO subjects (subject_name) VALUES ('Half-saved')")
        raise RuntimeError('crash between first write and commit')

    app.add_url_rule('/test-crash', 'test_crash', crashing_view, methods=['POST'])
    app.config['PROPAGATE_EXCEPTIONS'] = False
    assert client.post('/test-crash').status_code == 500

    other = connect(db_path, busy_timeout_ms=100)  # the next teacher must not be blocked
    try:
        other.execute("INSERT INTO subjects (subject_name) VALUES ('Next teacher')")
        other.commit()
    finally:
        other.close()
    assert q(db_path, "SELECT COUNT(*) FROM subjects WHERE subject_name = 'Half-saved'") == [(0,)]


def test_database_deleted_while_running_is_not_recreated_empty(app, client, db_path):
    import os
    os.remove(db_path)
    resp = client.post('/settings/subjects', data={'subject_name': 'Drama'})
    assert resp.status_code == 503
    assert not os.path.exists(db_path)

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

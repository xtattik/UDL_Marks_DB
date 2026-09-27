import sqlite3

import pytest


@pytest.fixture
def coded_client(client, db_path):
    conn = sqlite3.connect(db_path)
    conn.execute("UPDATE classes SET class_code = '7S' WHERE class_id = 3")
    conn.commit()
    conn.close()
    return client


# Each assertion targets the markup of the buggy list itself (not other lists on the page
# that already include the code), so it fails before the fix.

def test_history_shows_class_code(coded_client):
    assert '&#127891; Science Year 7 (7S)' in coded_client.get('/history').get_data(as_text=True)


def test_analytics_shows_class_code(coded_client):
    text = coded_client.get('/analytics').get_data(as_text=True)
    assert '<div class="cc-name">Science Year 7 (7S)</div>' in text


def test_home_recent_entries_show_class_code(coded_client):
    text = coded_client.get('/').get_data(as_text=True)
    assert '<span class="badge">Science Year 7 (7S)</span>' in text

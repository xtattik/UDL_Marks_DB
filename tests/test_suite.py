"""Rubric Tool Suite support: rubric sets, class lists, the marks inbox and backups."""
import csv
import io
import json
import sqlite3
import zipfile
from datetime import date

import pytest

from udl import backup, library, suite_import

LEVELS = ['emerging', 'developing', 'competent', 'proficient', 'mastery', 'extending']


def rubric_set(version='v1', title='Forces'):
    bullets = {level: [f'I can do {level}.'] for level in LEVELS}
    return {
        'format': 'rubric-library', 'format_version': 1, 'id': 'science-stage-4', 'name': 'Science Stage 4',
        'subject': 'Science', 'stage': 'Stage 4', 'year': None, 'version': version, 'generated': '2026-12-15',
        'levels': [], 'outcomes': [
            {'code': 'SC4-FOR-01', 'statement': 'describes the effects of forces', 'kind': 'content',
             'topics': [{'key': 'for-forces', 'title': title, 'kind': 'content',
                         'components': {'knowledge': bullets, 'application': bullets}}]},
            {'code': 'SC4-WS-01', 'statement': 'uses scientific tools', 'kind': 'skill',
             'topics': [{'key': 'ws-observing', 'title': 'Observing', 'kind': 'content',
                         'components': {'knowledge': bullets, 'application': bullets}}]},
        ],
    }


def upload(name, text):
    return (io.BytesIO(text.encode('utf-8') if isinstance(text, str) else text), name)


def q(db_path, sql, *args):
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


CLASS_CSV = ('student_id,first_name,last_name,year_group,subject,class_code\n'
             '900001,Ava,Nguyen,7,Science,7.1\n'
             '900002,Liam,Smith,7,Science,7.1\n')

MARK_COLUMNS = ['assessment_id', 'assessment_title', 'assessment_date', 'subject', 'year_group', 'class_code',
                'student_id', 'first_name', 'last_name', 'rubric_set', 'outcome_code', 'topic_key', 'topic_title',
                'component', 'level', 'score', 'evidence_note', 'comment', 'exported_at']


def marks_csv(rows, exported='2027-02-10T09:00:00'):
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(MARK_COLUMNS)
    for sid, first, last, code, topic, component, level, score in rows:
        writer.writerow(['asmt-1', 'Forces prac', '2027-02-10', 'Science', '7', '7.1', sid, first, last,
                         'science-stage-4', code, topic, 'Forces', component, level, score, '', f'Well done {first}', exported])
    return '﻿' + out.getvalue()


AVA = (900001, 'Ava', 'Nguyen', 'SC4-FOR-01', 'for-forces')


@pytest.fixture
def ready(client):
    client.post('/settings/rubrics', data={'files': [upload('s4.json', json.dumps(rubric_set()))]}, content_type='multipart/form-data')
    client.post('/settings/class-lists/import', data={'files': [upload('class.csv', CLASS_CSV)]}, content_type='multipart/form-data')
    return client


# ── rubric sets ──────────────────────────────────────────────────────────────

def test_rubric_set_creates_outcomes_and_topics(client, db_path):
    resp = client.post('/settings/rubrics', data={'files': [upload('s4.json', json.dumps(rubric_set()))]}, content_type='multipart/form-data')
    assert b'Added: Science Stage 4' in resp.data
    assert q(db_path, "SELECT title FROM topics t JOIN outcomes o USING (outcome_id) WHERE o.outcome_code = 'SC4-FOR-01'") == [('Forces',)]
    resp = client.post('/settings/rubrics', data={'files': [upload('s4.json', json.dumps(rubric_set()))]}, content_type='multipart/form-data')
    assert b'Already up to date: Science Stage 4' in resp.data
    resp = client.post('/settings/rubrics', data={'files': [upload('s4.json', json.dumps(rubric_set('v2', 'Forces and gravity')))]},
                       content_type='multipart/form-data')
    assert b'Updated to the newest version' in resp.data
    assert q(db_path, "SELECT COUNT(*), MAX(title) FROM topics WHERE topic_key = 'for-forces'") == [(1, 'Forces and gravity')]


def test_rubric_sets_from_a_zip(client, db_path):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, 'w', zipfile.ZIP_DEFLATED) as zf:
        zf.writestr('rubrics/science-stage-4.json', json.dumps(rubric_set()))
        zf.writestr('rubrics/notes.txt', 'ignored')
    resp = client.post('/settings/rubrics', data={'files': [upload('rubrics.zip', buf.getvalue())]}, content_type='multipart/form-data')
    assert b'Added: Science Stage 4' in resp.data


def test_not_a_rubric_file_is_reported(client):
    resp = client.post('/settings/rubrics', data={'files': [upload('x.json', '{"a": 1}')]}, content_type='multipart/form-data')
    assert b'x.json: not a rubric set' in resp.data


def test_stage6_exists():
    sets, problems = library.read_uploads([('p.json', json.dumps(dict(rubric_set(), stage='Stage 6')).encode())])
    assert sets and not problems


# ── class lists ──────────────────────────────────────────────────────────────

def test_class_list_import_and_download_round_trip(ready, db_path):
    assert q(db_path, "SELECT first_name FROM students WHERE student_id = 900001") == [('Ava',)]
    resp = ready.get('/settings/class-lists/download')
    rows = list(csv.reader(io.StringIO(resp.data.decode('utf-8-sig'))))
    assert rows[0] == ['student_id', 'first_name', 'last_name', 'year_group', 'subject', 'class_code']
    assert ['900001', 'Ava', 'Nguyen', 'Year 7', 'Science', '7.1'] in rows
    again = ready.post('/settings/class-lists/import', data={'files': [upload('class.csv', CLASS_CSV)]}, content_type='multipart/form-data')
    assert b'2 already enrolled' in again.data


def test_class_list_refuses_a_name_that_does_not_match_the_number(ready):
    bad = 'student_id,first_name,last_name,year_group,subject,class_code\n900001,Zed,Wrong,7,Science,7.1\n'
    resp = ready.post('/settings/class-lists/import', data={'files': [upload('c.csv', bad)]}, content_type='multipart/form-data')
    assert b'is Ava Nguyen in the database' in resp.data


# ── marks inbox ──────────────────────────────────────────────────────────────

def post_marks(client, text, confirm=False):
    resp = client.post('/marks/inbox', data={'files': [upload('marks.csv', text)]}, content_type='multipart/form-data')
    if confirm:
        payload = json.dumps([['marks.csv', text.lstrip('﻿')]])
        resp = client.post('/marks/inbox', data={'payload': payload, 'confirm': 'yes'})
    return resp


def test_preview_saves_nothing_and_confirm_saves(ready, db_path):
    text = marks_csv([AVA + ('knowledge', 'competent', 8), AVA + ('application', 'developing', 5)])
    resp = post_marks(ready, text)
    assert b'1 new' in resp.data and q(db_path, "SELECT COUNT(*) FROM attempts WHERE assessment_uid = 'asmt-1'") == [(0,)]
    resp = post_marks(ready, text, confirm=True)
    assert b'Saved: 1 new' in resp.data
    stored = q(db_path, """SELECT ao.component, ao.level, sd.score, t.topic_key, a.comment, a.class_id IS NOT NULL
        FROM attempts a JOIN attempt_outcomes ao USING (attempt_id) JOIN scoring_detail sd USING (attempt_outcome_id)
        JOIN topics t USING (topic_id) WHERE a.assessment_uid = 'asmt-1' ORDER BY ao.component""")
    assert stored == [('application', 'developing', 5, 'for-forces', 'Well done Ava', 1),
                      ('knowledge', 'competent', 8, 'for-forces', 'Well done Ava', 1)]


def test_importing_the_same_file_twice_is_skipped(ready, db_path):
    text = marks_csv([AVA + ('knowledge', 'competent', 8)])
    post_marks(ready, text, confirm=True)
    resp = post_marks(ready, text)
    assert b'1 already imported' in resp.data and b'Nothing new to save' in resp.data
    post_marks(ready, text, confirm=True)
    assert q(db_path, "SELECT COUNT(*) FROM attempts WHERE assessment_uid = 'asmt-1'") == [(1,)]


def test_a_newer_export_replaces_the_older_marks(ready, db_path):
    post_marks(ready, marks_csv([AVA + ('knowledge', 'competent', 8)]), confirm=True)
    newer = marks_csv([AVA + ('knowledge', 'proficient', 11), AVA + ('application', 'competent', 8)], exported='2027-02-12T09:00:00')
    assert b'1 changed' in post_marks(ready, newer).data
    post_marks(ready, newer, confirm=True)
    assert q(db_path, """SELECT COUNT(DISTINCT a.attempt_id), COUNT(*), MAX(sd.score) FROM attempts a
        JOIN attempt_outcomes ao USING (attempt_id) JOIN scoring_detail sd USING (attempt_outcome_id)
        WHERE a.assessment_uid = 'asmt-1'""") == [(1, 2, 11)]


def test_two_exports_in_one_batch_use_the_newest(app, ready, db_path):
    old = marks_csv([AVA + ('knowledge', 'competent', 8)], exported='2027-02-10T09:00:00')
    new = marks_csv([AVA + ('knowledge', 'mastery', 14)], exported='2027-02-11T09:00:00')
    with app.app_context():
        from udl.db import get_db_connection
        items, problems = suite_import.plan(get_db_connection(), [('old.csv', old), ('new.csv', new)])
    assert not problems and len(items) == 1 and items[0].marks[0]['score'] == 14


def test_name_mismatch_and_unknown_rubric_are_not_imported(ready, db_path):
    text = marks_csv([(900001, 'Liam', 'Smith', 'SC4-FOR-01', 'for-forces', 'knowledge', 'competent', 8),
                      (900002, 'Liam', 'Smith', 'SC9-XXX-01', 'nope', 'knowledge', 'competent', 8)])
    resp = post_marks(ready, text)
    assert b'the file says Liam Smith but student 900001 is Ava Nguyen' in resp.data
    assert b'SC9-XXX-01' in resp.data and b'2 with problems' in resp.data
    post_marks(ready, text, confirm=True)
    assert q(db_path, "SELECT COUNT(*) FROM attempts WHERE assessment_uid = 'asmt-1'") == [(0,)]


def test_old_marking_tool_file_is_pointed_elsewhere(ready):
    resp = post_marks(ready, 'Name,Student ID,SC4-WS-01 Observing,Comment\nAva,900001,8,x\n')
    assert b'not a Rubric Tool Suite marks file' in resp.data


# ── backups ──────────────────────────────────────────────────────────────────

def test_daily_and_monthly_backups_are_made_once_and_pruned(db_path, app):
    made = backup.scheduled(db_path, date(2027, 2, 1))
    assert sorted(p.name for p in made) == ['udl-marks-daily-2027-02-01.sqlite', 'udl-marks-monthly-2027-02.sqlite']
    assert backup.scheduled(db_path, date(2027, 2, 1)) == []
    for day in range(2, 20):
        backup.scheduled(db_path, date(2027, 2, day))
    names = [b['name'] for b in backup.listing(db_path)]
    assert sum(n.startswith('udl-marks-daily') for n in names) == 14
    assert 'udl-marks-daily-2027-02-01.sqlite' not in names


def test_back_up_now(client, db_path):
    resp = client.post('/settings/backups')
    assert b'Backed up to udl-marks-manual-' in resp.data


def test_reports_still_open_with_suite_marks(ready, db_path):
    post_marks(ready, marks_csv([AVA + ('knowledge', 'competent', 8), AVA + ('application', 'mastery', 14)]), confirm=True)
    class_id = q(db_path, "SELECT class_id FROM classes WHERE class_code = '7.1'")[0][0]
    for url in ('/', '/history', '/analytics', '/student/900001', f'/analytics/class/{class_id}', '/student/900001/export',
                '/settings/rubrics', '/settings/class-lists', '/settings/backups', '/marks/inbox', '/settings'):
        assert ready.get(url).status_code == 200, url

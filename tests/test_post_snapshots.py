"""Characterisation tests for the pages rendered *after* a form POST: result summaries,
validation errors and skip reasons. Snapshots share tests/snapshots/ with a `post_` prefix.

Regenerate only when a page is meant to change:
    UPDATE_SNAPSHOTS=1 python -m pytest tests/test_post_snapshots.py
"""
import io

import pytest

from test_characterisation import SNAP_DIR, UPDATE, normalise

MARKS_CSV = (
    "Name,Student ID,SC4-WS-04 Processing,ZZ-NOPE-01 Unknown,Scale Average,Comment\n"
    "No Id,,5,,5,\n"
    "Bad Id,abc,5,,5,\n"
    "Ghost,99999,5,,5,\n"
    "Blank Scores,10002,,,,\n"
    "Alex Smith,10001,9.6,7,9,Good work\n"
)
STUDENTS_CSV = (
    "student_id,first_name,last_name,year_group\n"
    ",Missing,Id,7\n"
    "abc,Bad,Id,7\n"
    "10001,Alexandra,Smith,7\n"
    "20002,New,Kid,8\n"
)
ENROL_CSV = (
    "student_id,subject_name,year_group,class_code\n"
    ",Science,7,\n"
    "abc,Science,7,\n"
    "99999,Science,7,\n"
    "10001,Science,12,\n"
    "10006,PDHPE,8,8P\n"
    "10006,PDHPE,8,8P\n"
)

# (name, url, form data, name of CSV to attach as csv_file or None)
POSTS = [
    ('post_marks_new_no_outcomes', '/marks/new',
     {'student_id': '10004', 'assessment_title': 'X', 'attempt_date': '2026-07-01',
      'class_id': '3', 'outcome_ids': ''}, None),
    ('post_bulk_missing_fields', '/marks/bulk', {'assessment_title': ''}, None),
    ('post_bulk_results', '/marks/bulk',
     {'assessment_title': 'Bulk Quiz', 'attempt_date': '2026-07-02', 'class_id': '3',
      'outcome_ids': '4', 'student_ids': '10001,10002,99999', 's10001o4': '8', 's10002o4': ''}, None),
    ('post_import_missing_file', '/marks/import', {'assessment_title': 'T'}, None),
    ('post_import_results', '/marks/import',
     {'assessment_title': 'Imported Task', 'attempt_date': '2026-07-03', 'class_id': '3'}, MARKS_CSV),
    ('post_student_new_missing_name', '/settings/students/new',
     {'student_id': '30001', 'first_name': '', 'last_name': ''}, None),
    ('post_student_new_bad_id', '/settings/students/new',
     {'student_id': 'abc', 'first_name': 'A', 'last_name': 'B'}, None),
    ('post_student_edit_missing_name', '/settings/student/10001/edit',
     {'first_name': '', 'last_name': 'Smith'}, None),
    ('post_students_import_missing_file', '/settings/students/import', {}, None),
    ('post_students_import_results', '/settings/students/import', {}, STUDENTS_CSV),
    ('post_classes_add_missing', '/settings/classes', {'action': 'add', 'subject_id': '', 'year_group': ''}, None),
    ('post_classes_add_no_stage', '/settings/classes',
     {'action': 'add', 'subject_id': '2', 'year_group': 'Year 12'}, None),
    ('post_subjects_missing_name', '/settings/subjects', {'subject_name': ''}, None),
    ('post_outcomes_add_missing', '/settings/outcomes',
     {'action': 'add', 'outcome_code': '', 'outcome_name': ''}, None),
    ('post_outcomes_add_duplicate', '/settings/outcomes',
     {'action': 'add', 'outcome_code': 'SC4-WS-01', 'outcome_name': 'Dup', 'is_theoretical': '1'}, None),
    ('post_roster_unknown_action', '/settings/class/3/roster', {'action': 'bogus'}, None),
    ('post_enrol_import_missing_file', '/settings/enrollments/import', {}, None),
    ('post_enrol_import_results', '/settings/enrollments/import', {}, ENROL_CSV),
]


@pytest.mark.parametrize('name,url,data,csv_text', POSTS, ids=[p[0] for p in POSTS])
def test_post_result_matches_snapshot(client, name, url, data, csv_text):
    data = dict(data)
    if csv_text is not None:
        data['csv_file'] = (io.BytesIO(csv_text.encode('utf-8')), 'upload.csv')
    resp = client.post(url, data=data, content_type='multipart/form-data')
    body = f'STATUS {resp.status_code}\n' + normalise(resp.get_data(as_text=True))
    snap = SNAP_DIR / f'{name}.txt'
    if UPDATE:
        with open(snap, 'w', encoding='utf-8', newline='') as f:
            f.write(body)
        return
    assert snap.exists(), f'Missing snapshot {snap.name}; run with UPDATE_SNAPSHOTS=1'
    with open(snap, encoding='utf-8', newline='') as f:
        assert body == f.read()

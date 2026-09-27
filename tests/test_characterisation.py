"""Characterisation tests: every GET page must render exactly as it did before refactoring.

Regenerate snapshots only when a page is *meant* to change:
    UPDATE_SNAPSHOTS=1 python -m pytest tests/test_characterisation.py
"""
import os
from datetime import date
from pathlib import Path

import pytest

SNAP_DIR = Path(__file__).parent / 'snapshots'
UPDATE = os.environ.get('UPDATE_SNAPSHOTS') == '1'

# Class ids follow the demo seed order: Maths Y7=1, Maths Y9=2, Science Y7=3, Science Y9=4, English Y7=5, English Y9=6.
GET_ROUTES = [
    ('home', '/'),
    ('marks_new', '/marks/new'),
    ('marks_bulk', '/marks/bulk'),
    ('marks_import', '/marks/import'),
    ('history', '/history'),
    ('student_10001', '/student/10001'),
    ('student_10001_science', '/student/10001?subject_id=2'),
    ('student_10011_stage5', '/student/10011?stage=Stage+5'),
    ('student_export_10001', '/student/10001/export'),
    ('analytics', '/analytics'),
    ('class_3_peak', '/analytics/class/3'),
    ('class_3_avg', '/analytics/class/3?view=avg'),
    ('class_4_peak', '/analytics/class/4'),
    ('settings', '/settings'),
    ('students', '/settings/students'),
    ('students_search', '/settings/students?q=Sm&year=Year+7'),
    ('student_new', '/settings/students/new'),
    ('student_edit', '/settings/student/10001/edit'),
    ('students_import', '/settings/students/import'),
    ('classes', '/settings/classes'),
    ('subjects', '/settings/subjects'),
    ('roster_3', '/settings/class/3/roster'),
    ('roster_3_search', '/settings/class/3/roster?q=Gar'),
    ('outcomes', '/settings/outcomes'),
    ('outcomes_unset', '/settings/outcomes?unset=1'),
    ('enrolments_import', '/settings/enrollments/import'),
    ('api_students_by_class', '/api/students_by_class?class_id=3'),
    ('api_outcomes', '/api/outcomes?q=WS'),
]


def normalise(body):
    return body.replace(date.today().isoformat(), '<TODAY>')


@pytest.mark.parametrize('name,url', GET_ROUTES, ids=[n for n, _ in GET_ROUTES])
def test_page_matches_snapshot(client, name, url):
    resp = client.get(url)
    assert resp.status_code == 200
    body = normalise(resp.get_data(as_text=True))
    snap = SNAP_DIR / f'{name}.txt'
    if UPDATE:
        SNAP_DIR.mkdir(exist_ok=True)
        with open(snap, 'w', encoding='utf-8', newline='') as f:
            f.write(body)
        return
    assert snap.exists(), f'Missing snapshot {snap.name}; run with UPDATE_SNAPSHOTS=1'
    with open(snap, encoding='utf-8', newline='') as f:
        assert body == f.read()

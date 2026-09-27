import io

from helpers import class_id, outcome_id, q

SCORES_SQL = """
    SELECT a.student_id, sd.score FROM attempts a
    JOIN attempt_outcomes ao ON ao.attempt_id = a.attempt_id
    JOIN scoring_detail sd ON sd.attempt_outcome_id = ao.attempt_outcome_id
    WHERE a.assessment_title = ? ORDER BY a.student_id
"""


def csv_upload(text, name='upload.csv'):
    return (io.BytesIO(text.encode('utf-8')), name)


def test_single_entry_saves_and_clamps(client, db_path):
    oid = outcome_id(db_path, 'SC4-WS-04')
    resp = client.post('/marks/new', data={
        'student_id': '10004', 'assessment_title': 'Quiz 1', 'attempt_date': '2026-07-01',
        'class_id': str(class_id(db_path, 'Science', 'Year 7')),
        'outcome_ids': str(oid), f'score_{oid}': '99'})
    assert resp.status_code == 302
    assert q(db_path, SCORES_SQL, ('Quiz 1',)) == [(10004, 16)]


def test_single_entry_without_outcomes_is_rejected(client, db_path):
    resp = client.post('/marks/new', data={
        'student_id': '10004', 'assessment_title': 'Empty', 'attempt_date': '2026-07-01',
        'class_id': '3', 'outcome_ids': ''})
    assert resp.status_code == 400
    assert q(db_path, SCORES_SQL, ('Empty',)) == []


def test_bulk_entry_skips_blank_rows(client, db_path):
    oid = outcome_id(db_path, 'SC4-WS-04')
    resp = client.post('/marks/bulk', data={
        'assessment_title': 'Bulk Quiz', 'attempt_date': '2026-07-02', 'class_id': '3',
        'outcome_ids': str(oid), 'student_ids': '10001,10002',
        f's10001o{oid}': '8', f's10002o{oid}': ''})
    assert resp.status_code == 200
    assert q(db_path, SCORES_SQL, ('Bulk Quiz',)) == [(10001, 8)]


def test_csv_import_rounds_scores_and_reports_unknown_students(client, db_path):
    text = ("Name,Student ID,SC4-WS-04 Processing,Scale Average,Comment\n"
            "Alex Smith,10001,9.6,9,Good work\n"
            "Nobody,99999,5,5,\n")
    resp = client.post('/marks/import', content_type='multipart/form-data', data={
        'assessment_title': 'Imported Task', 'attempt_date': '2026-07-03', 'class_id': '3',
        'csv_file': csv_upload(text)})
    assert resp.status_code == 200
    assert q(db_path, SCORES_SQL, ('Imported Task',)) == [(10001, 10)]
    assert 'not found in database' in resp.get_data(as_text=True)


def test_new_student_then_duplicate_id(client, db_path):
    form = {'student_id': '20001', 'first_name': 'Robin', 'last_name': 'Lee', 'year_group': 'Year 8'}
    assert client.post('/settings/students/new', data=form).status_code == 302
    assert q(db_path, "SELECT first_name, last_name, year_group FROM students WHERE student_id = 20001") \
        == [('Robin', 'Lee', 'Year 8')]
    assert 'already exists' in client.post('/settings/students/new', data=form).get_data(as_text=True)


def test_edit_student(client, db_path):
    resp = client.post('/settings/student/10001/edit',
                       data={'first_name': 'Alexis', 'last_name': 'Smith', 'year_group': 'Year 8'})
    assert resp.status_code == 302
    assert q(db_path, "SELECT first_name, year_group FROM students WHERE student_id = 10001") \
        == [('Alexis', 'Year 8')]


def test_student_csv_import_upserts_and_normalises_year(client, db_path):
    text = "student_id,first_name,last_name,year_group\n10001,Alexandra,Smith,7\n20002,New,Kid,8\n"
    resp = client.post('/settings/students/import', content_type='multipart/form-data',
                       data={'csv_file': csv_upload(text)})
    assert resp.status_code == 200
    assert q(db_path, "SELECT student_id, first_name, year_group FROM students "
                      "WHERE student_id IN (10001, 20002) ORDER BY student_id") \
        == [(10001, 'Alexandra', 'Year 7'), (20002, 'New', 'Year 8')]


def test_add_class_with_code_and_update_code(client, db_path):
    sci = q(db_path, "SELECT subject_id FROM subjects WHERE subject_name = 'Science'")[0][0]
    client.post('/settings/classes', data={'action': 'add', 'subject_id': str(sci),
                                           'year_group': 'Year 8', 'class_code': '8S'})
    rows = q(db_path, "SELECT class_id, class_code FROM classes WHERE year_group = 'Year 8'")
    assert [r[1] for r in rows] == ['8S']
    client.post('/settings/classes', data={'action': 'update_code', 'class_id': str(rows[0][0]),
                                           'class_code': '8T'})
    assert q(db_path, "SELECT class_code FROM classes WHERE class_id = ?", (rows[0][0],)) == [('8T',)]


def test_add_subject_and_reject_duplicate(client, db_path):
    client.post('/settings/subjects', data={'subject_name': 'Drama'})
    assert q(db_path, "SELECT COUNT(*) FROM subjects WHERE subject_name = 'Drama'") == [(1,)]
    assert 'already exists' in client.post('/settings/subjects', data={'subject_name': 'Drama'}) \
        .get_data(as_text=True)


def test_roster_add_and_remove(client, db_path):
    enrolled = "SELECT COUNT(*) FROM student_classes WHERE student_id = 10006 AND class_id = 3"
    client.post('/settings/class/3/roster', data={'action': 'add', 'student_id': '10006'})
    assert q(db_path, enrolled) == [(1,)]
    client.post('/settings/class/3/roster', data={'action': 'remove', 'student_id': '10006'})
    assert q(db_path, enrolled) == [(0,)]


def test_outcome_add_and_update(client, db_path):
    client.post('/settings/outcomes', data={'action': 'add', 'outcome_code': 'sc4-new-01',
                                            'outcome_name': 'New outcome', 'is_theoretical': '0',
                                            'subject_id': '', 'stage_id': ''})
    oid, subj = q(db_path, "SELECT outcome_id, subject_id FROM outcomes WHERE outcome_code = 'SC4-NEW-01'")[0]
    assert subj is None
    client.post('/settings/outcomes', data={'action': 'update', 'outcome_id': str(oid),
                                            'subject_id': '2', 'stage_id': '2'})
    assert q(db_path, "SELECT subject_id, stage_id FROM outcomes WHERE outcome_id = ?", (oid,)) == [(2, 2)]


def test_enrolment_import_creates_subject_and_class(client, db_path):
    text = "student_id,subject_name,year_group,class_code\n10006,PDHPE,8,8P\n10006,PDHPE,8,8P\n"
    resp = client.post('/settings/enrollments/import', content_type='multipart/form-data',
                       data={'csv_file': csv_upload(text)})
    assert resp.status_code == 200
    rows = q(db_path, """
        SELECT s.subject_name, c.year_group, c.class_code FROM student_classes sc
        JOIN classes c ON c.class_id = sc.class_id JOIN subjects s ON s.subject_id = c.subject_id
        WHERE sc.student_id = 10006 AND s.subject_name = 'PDHPE'""")
    assert rows == [('PDHPE', 'Year 8', '8P')]
    assert 'Already enrolled' in resp.get_data(as_text=True)

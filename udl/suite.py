"""Working with the Rubric Tool Suite: rubric sets, class lists, the marks inbox, and backups."""
import csv
import io
import json

from flask import Blueprint, Response, current_app, redirect, render_template, request, url_for

from . import backup, library, suite_import
from .db import class_label_sql, get_db_connection

bp = Blueprint('suite', __name__)

CLASS_COLUMNS = ['student_id', 'first_name', 'last_name', 'year_group', 'subject', 'class_code']


def _uploads(field):
    return [(f.filename or 'file', f.read()) for f in request.files.getlist(field) if f and f.filename]


# ── Rubric sets ──────────────────────────────────────────────────────────────

@bp.route('/settings/rubrics', methods=['GET', 'POST'])
def rubric_sets():
    conn = get_db_connection()
    report = None
    if request.method == 'POST':
        sets, problems = library.read_uploads(_uploads('files'))
        report = {'added': [], 'updated': [], 'unchanged': [], 'problems': problems}
        for doc in sets:
            try:
                report[library.install(conn, doc)].append(doc['name'])
            except library.LibraryError as err:
                report['problems'].append(str(err))
        conn.commit()
    rows = conn.execute("""
        SELECT r.set_id, r.name, r.version, r.generated, r.installed_at,
               (SELECT COUNT(*) FROM topics t WHERE t.set_id = r.set_id) AS topic_count
        FROM rubric_sets r ORDER BY r.name
    """).fetchall()
    conn.close()
    return render_template('suite_rubrics.html', sets=rows, report=report)


# ── Class lists (the same file the Rubric Tool Suite imports) ────────────────

def _class_rows(conn, class_ids=None):
    where = f"WHERE c.class_id IN ({','.join('?' * len(class_ids))})" if class_ids else ''
    return conn.execute(f"""
        SELECT s.student_id, s.first_name, s.last_name, c.year_group, subj.subject_name, COALESCE(c.class_code, '') AS class_code
        FROM student_classes sc
        JOIN students s ON s.student_id = sc.student_id
        JOIN classes c ON c.class_id = sc.class_id
        JOIN subjects subj ON subj.subject_id = c.subject_id
        {where}
        ORDER BY subj.subject_name, c.year_group, c.class_code, s.last_name, s.first_name
    """, class_ids or []).fetchall()


@bp.route('/settings/class-lists')
def class_lists():
    conn = get_db_connection()
    classes = conn.execute(f"""
        SELECT c.class_id, {class_label_sql('c')} AS class_name,
               (SELECT COUNT(*) FROM student_classes sc WHERE sc.class_id = c.class_id) AS student_count
        FROM classes c JOIN subjects subj ON c.subject_id = subj.subject_id
        ORDER BY subj.subject_name, c.year_group, c.class_code
    """).fetchall()
    conn.close()
    return render_template('suite_class_lists.html', classes=classes, columns=CLASS_COLUMNS)


@bp.route('/settings/class-lists/download')
def download_class_lists():
    ids = [int(x) for x in request.args.getlist('class_id') if x.isdigit()]
    conn = get_db_connection()
    rows = _class_rows(conn, ids or None)
    conn.close()
    out = io.StringIO()
    writer = csv.writer(out, lineterminator='\r\n')
    writer.writerow(CLASS_COLUMNS)
    for r in rows:
        writer.writerow([r['student_id'], r['first_name'], r['last_name'], r['year_group'], r['subject_name'], r['class_code']])
    name = 'class-lists.csv' if len(ids) != 1 else f'class-list-{ids[0]}.csv'
    return Response('﻿' + out.getvalue(), mimetype='text/csv',
                    headers={'Content-Disposition': f'attachment; filename="{name}"'})


def import_class_list(conn, text):
    """Add or update students and their class enrolments from a class list CSV. Returns (results, counts)."""
    c = conn.cursor()
    reader = csv.DictReader(io.StringIO(text.lstrip('﻿')))
    header = [h.strip().lower() for h in (reader.fieldnames or [])]
    missing = [col for col in CLASS_COLUMNS if col != 'class_code' and col not in header]
    if missing:
        return [{'label': 'File', 'status': 'error', 'detail': f"missing column(s): {', '.join(missing)}"}], {'error': 1}
    results, counts = [], {'added': 0, 'enrolled': 0, 'already': 0, 'error': 0}
    for n, raw in enumerate(reader, start=2):
        row = {(k or '').strip().lower(): (v or '').strip() for k, v in raw.items()}
        year = f"Year {row['year_group']}" if row['year_group'].isdigit() else row['year_group']
        label = f"{row['first_name']} {row['last_name']}".strip() or f'row {n}'
        if not row['student_id'].isdigit() or not row['first_name'] or not row['subject'] or not year:
            counts['error'] += 1
            results.append({'label': label, 'status': 'error', 'detail': f'row {n}: needs a numeric student_id, first_name, subject and year_group'})
            continue
        sid = int(row['student_id'])
        stage = c.execute("SELECT stage_id FROM stage_years WHERE year_group = ?", (year,)).fetchone()
        if not stage:
            counts['error'] += 1
            results.append({'label': label, 'status': 'error', 'detail': f'year group "{year}" is not recognised'})
            continue
        student = c.execute("SELECT first_name, last_name FROM students WHERE student_id = ?", (sid,)).fetchone()
        if student is None:
            c.execute("INSERT INTO students (student_id, first_name, last_name, year_group) VALUES (?, ?, ?, ?)",
                      (sid, row['first_name'], row['last_name'], year))
            counts['added'] += 1
        elif (student[0], student[1]) != (row['first_name'], row['last_name']):
            counts['error'] += 1
            results.append({'label': label, 'status': 'error',
                            'detail': f'student {sid} is {student[0]} {student[1]} in the database; check the student number'})
            continue
        subj = c.execute("SELECT subject_id FROM subjects WHERE subject_name = ?", (row['subject'],)).fetchone()
        if subj:
            subject_id = subj[0]
        else:
            c.execute("INSERT INTO subjects (subject_name) VALUES (?)", (row['subject'],))
            subject_id = c.lastrowid
        code = row.get('class_code') or None
        cls = c.execute("SELECT class_id FROM classes WHERE subject_id = ? AND year_group = ? AND COALESCE(class_code, '') = COALESCE(?, '')",
                        (subject_id, year, code)).fetchone()
        if cls:
            class_id = cls[0]
        else:
            c.execute("INSERT INTO classes (subject_id, year_group, stage_id, class_code) VALUES (?, ?, ?, ?)",
                      (subject_id, year, stage[0], code))
            class_id = c.lastrowid
        if c.execute("SELECT 1 FROM student_classes WHERE student_id = ? AND class_id = ?", (sid, class_id)).fetchone():
            counts['already'] += 1
            continue
        c.execute("INSERT INTO student_classes (student_id, class_id) VALUES (?, ?)", (sid, class_id))
        counts['enrolled'] += 1
        results.append({'label': label, 'status': 'ok',
                        'detail': f"enrolled in {row['subject']} {year}" + (f' ({code})' if code else '')})
    conn.commit()
    return results, counts


@bp.route('/settings/class-lists/import', methods=['POST'])
def import_class_lists():
    conn = get_db_connection()
    results, counts = [], {}
    for name, data in _uploads('files'):
        file_results, file_counts = import_class_list(conn, data.decode('utf-8-sig', errors='replace'))
        results += [dict(r, label=f"{name}: {r['label']}") for r in file_results]
        for k, v in file_counts.items():
            counts[k] = counts.get(k, 0) + v
    conn.close()
    return render_template('suite_class_import.html', results=results, counts=counts)


# ── Marks inbox ──────────────────────────────────────────────────────────────

def _decode_files():
    """Uploaded files, or (on Confirm) the same files carried in the preview form."""
    if request.form.get('payload'):
        return json.loads(request.form['payload'])
    return [[name, data.decode('utf-8-sig', errors='replace')] for name, data in _uploads('files') if name.lower().endswith('.csv')]


@bp.route('/marks/inbox', methods=['GET', 'POST'])
def marks_inbox():
    if request.method == 'GET':
        return render_template('suite_inbox.html', stage='upload')
    files = _decode_files()
    if not files:
        return render_template('suite_inbox.html', stage='upload', error='Choose one or more marks files (.csv) exported from the Rubric Tool Suite.')
    conn = get_db_connection()
    items, problems = suite_import.plan(conn, files)
    if request.form.get('confirm') == 'yes':
        counts = suite_import.apply(conn, items)
        conn.close()
        return render_template('suite_inbox.html', stage='done', items=items, problems=problems, counts=counts)
    conn.close()
    counts = {s: sum(1 for i in items if i.status == s) for s in ('new', 'changed', 'same', 'error')}
    return render_template('suite_inbox.html', stage='preview', items=items, problems=problems, counts=counts,
                           payload=json.dumps(files))


# ── Backups ──────────────────────────────────────────────────────────────────

@bp.route('/settings/backups', methods=['GET', 'POST'])
def backups():
    path = current_app.config['DATABASE']
    made = None
    if request.method == 'POST':
        made = backup.manual(path).name
    return render_template('suite_backups.html', backups=backup.listing(path), folder=str(backup.backup_dir(path)), made=made)

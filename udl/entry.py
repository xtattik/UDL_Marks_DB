"""Mark entry: single entry, bulk grid, CSV import, and the JSON helpers those forms use."""
import csv
import io
from datetime import date

from flask import Blueprint, jsonify, redirect, render_template, request, url_for

from .db import get_db_connection
from .scoring import MAX_SCORE

bp = Blueprint('entry', __name__)


@bp.route('/marks/new', methods=['GET', 'POST'])
def marks_entry():
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("""
        SELECT c.class_id AS id,
               subj.subject_name || ' ' || c.year_group ||
                   CASE WHEN c.class_code IS NOT NULL AND c.class_code != ''
                        THEN ' (' || c.class_code || ')' ELSE '' END AS class_name,
               subj.subject_name,
               c.year_group,
               c.stage_id,
               sg.stage_name
        FROM classes c
        JOIN subjects subj ON c.subject_id = subj.subject_id
        JOIN stages sg ON c.stage_id = sg.stage_id
        ORDER BY c.year_group, subj.subject_name, c.class_code
    """)
    classes = c.fetchall()

    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]

    c.execute("""
        SELECT outcome_id AS id,
               outcome_code AS code,
               outcome_name AS description,
               CASE WHEN is_theoretical THEN 'Theoretical' ELSE 'Applied' END AS focus_type,
               subject_id,
               stage_id
        FROM outcomes ORDER BY outcome_code
    """)
    outcomes = [dict(row) for row in c.fetchall()]

    if request.method == 'POST':
        try:
            student_id = int(request.form['student_id'])
            assessment_title = request.form['assessment_title'].strip()
            attempt_date = request.form['attempt_date']
            class_id = int(request.form['class_id'])

            ids_raw = request.form.get('outcome_ids', '')
            outcome_ids = [int(x) for x in ids_raw.split(',') if x.strip().isdigit()]

            if not outcome_ids:
                conn.close()
                return "No outcomes selected.", 400

            c.execute("""
                INSERT INTO attempts (student_id, class_id, attempt_date, assessment_title)
                VALUES (?, ?, ?, ?)
            """, (student_id, class_id, attempt_date, assessment_title))
            attempt_id = c.lastrowid

            for oid in outcome_ids:
                raw = request.form.get(f'score_{oid}', '0')
                score = max(0, min(MAX_SCORE, int(raw) if raw.isdigit() else 0))

                c.execute(
                    "INSERT INTO attempt_outcomes (attempt_id, outcome_id) VALUES (?, ?)",
                    (attempt_id, oid)
                )
                ao_id = c.lastrowid
                c.execute(
                    "INSERT INTO scoring_detail (attempt_outcome_id, score) VALUES (?, ?)",
                    (ao_id, score)
                )

            conn.commit()
            conn.close()
            return redirect(url_for('analytics.index'))

        except Exception as e:
            conn.rollback()
            conn.close()
            print(f"marks_entry error: {e}")
            return f"Error saving marks: {e}", 500

    conn.close()
    return render_template('marks_entry.html',
        classes=classes, outcomes=outcomes,
        year_groups=year_groups,
        today=date.today().isoformat(), max_score=MAX_SCORE,
    )


@bp.route('/marks/bulk', methods=['GET', 'POST'])
def bulk_entry():
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("""
        SELECT c.class_id AS id,
               subj.subject_name || ' ' || c.year_group ||
                   CASE WHEN c.class_code IS NOT NULL AND c.class_code != ''
                        THEN ' (' || c.class_code || ')' ELSE '' END AS class_name,
               subj.subject_name, c.year_group, c.stage_id, sg.stage_name
        FROM classes c
        JOIN subjects subj ON c.subject_id = subj.subject_id
        JOIN stages sg ON c.stage_id = sg.stage_id
        ORDER BY c.year_group, subj.subject_name, c.class_code
    """)
    classes = c.fetchall()

    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]

    c.execute("""
        SELECT outcome_id AS id, outcome_code AS code, outcome_name AS description,
               CASE WHEN is_theoretical THEN 'Theoretical' ELSE 'Applied' END AS focus_type,
               subject_id, stage_id
        FROM outcomes ORDER BY outcome_code
    """)
    outcomes = [dict(row) for row in c.fetchall()]

    if request.method == 'POST':
        assessment_title = request.form.get('assessment_title', '').strip()
        attempt_date     = request.form.get('attempt_date', date.today().isoformat())
        class_id_raw     = request.form.get('class_id', '').strip()
        class_id         = int(class_id_raw) if class_id_raw.isdigit() else None
        outcome_ids      = [int(x) for x in request.form.get('outcome_ids', '').split(',') if x.strip().isdigit()]
        student_ids      = [int(x) for x in request.form.get('student_ids', '').split(',') if x.strip().isdigit()]

        if not assessment_title or not outcome_ids or not student_ids:
            conn.close()
            return render_template('bulk_entry.html',
                classes=classes, year_groups=year_groups, outcomes=outcomes,
                error='Assessment title, at least one outcome, and at least one student are required.',
                today=date.today().isoformat(), max_score=MAX_SCORE)

        results, saved, skipped = [], 0, 0

        for student_id in student_ids:
            stu = c.execute(
                "SELECT first_name, last_name FROM students WHERE student_id=?", (student_id,)
            ).fetchone()
            if not stu:
                skipped += 1
                results.append({'name': f'ID {student_id}', 'status': 'skipped', 'detail': 'Student not found'})
                continue

            full_name = f"{stu['last_name']}, {stu['first_name']}"
            scores = []
            for oid in outcome_ids:
                raw = request.form.get(f's{student_id}o{oid}', '').strip()
                if raw and raw.isdigit():
                    scores.append((oid, max(0, min(MAX_SCORE, int(raw)))))

            if not scores:
                skipped += 1
                results.append({'name': full_name, 'status': 'skipped', 'detail': 'No scores entered'})
                continue

            c.execute(
                "INSERT INTO attempts (student_id, class_id, attempt_date, assessment_title) VALUES (?,?,?,?)",
                (student_id, class_id, attempt_date, assessment_title)
            )
            attempt_id = c.lastrowid
            for oid, score in scores:
                c.execute("INSERT INTO attempt_outcomes (attempt_id, outcome_id) VALUES (?,?)", (attempt_id, oid))
                c.execute("INSERT INTO scoring_detail (attempt_outcome_id, score) VALUES (?,?)", (c.lastrowid, score))

            saved += 1
            results.append({'name': full_name, 'status': 'ok',
                             'detail': f'{len(scores)} outcome{"s" if len(scores)!=1 else ""} saved'})

        conn.commit()
        conn.close()
        return render_template('bulk_entry.html',
            classes=classes, year_groups=year_groups, outcomes=outcomes,
            results=results, saved=saved, skipped=skipped,
            today=date.today().isoformat(), max_score=MAX_SCORE)

    conn.close()
    return render_template('bulk_entry.html',
        classes=classes, year_groups=year_groups, outcomes=outcomes,
        today=date.today().isoformat(), max_score=MAX_SCORE)


@bp.route('/marks/import', methods=['GET', 'POST'])
def import_marks():
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("""
        SELECT c.class_id AS id,
               subj.subject_name || ' ' || c.year_group ||
                   CASE WHEN c.class_code IS NOT NULL AND c.class_code != ''
                        THEN ' (' || c.class_code || ')' ELSE '' END AS class_name,
               subj.subject_name, c.year_group, sg.stage_name
        FROM classes c
        JOIN subjects subj ON c.subject_id = subj.subject_id
        JOIN stages sg ON c.stage_id = sg.stage_id
        ORDER BY c.year_group, subj.subject_name, c.class_code
    """)
    classes = c.fetchall()

    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]

    if request.method == 'POST':
        assessment_title = request.form.get('assessment_title', '').strip()
        attempt_date     = request.form.get('attempt_date', date.today().isoformat())
        class_id_raw     = request.form.get('class_id', '').strip()
        class_id         = int(class_id_raw) if class_id_raw.isdigit() else None
        uploaded         = request.files.get('csv_file')

        if not uploaded or not assessment_title:
            conn.close()
            return render_template('import_marks.html',
                classes=classes, year_groups=year_groups,
                error='Assessment title and CSV file are both required.',
                today=date.today().isoformat())

        SKIP_COLS = {'Name', 'Student ID', 'Scale Average', 'Comment'}

        text    = uploaded.stream.read().decode('utf-8-sig')
        reader  = csv.DictReader(io.StringIO(text))
        headers = reader.fieldnames or []
        outcome_cols = [h for h in headers if h not in SKIP_COLS]

        # outcome code is the first whitespace-separated token of the column header
        def parse_code(col):
            parts = col.split()
            return parts[0] if parts else col

        c.execute("SELECT outcome_id, outcome_code FROM outcomes")
        outcome_map = {row['outcome_code']: row['outcome_id'] for row in c.fetchall()}

        results  = []
        imported = 0
        skipped  = 0

        for row in reader:
            student_name   = (row.get('Name') or '').strip()
            student_id_raw = (row.get('Student ID') or '').strip()

            if not student_id_raw:
                skipped += 1
                results.append({'name': student_name or '(blank)', 'status': 'skipped', 'detail': 'No Student ID'})
                continue

            try:
                student_id = int(student_id_raw)
            except ValueError:
                skipped += 1
                results.append({'name': student_name, 'status': 'skipped', 'detail': f'Invalid Student ID: {student_id_raw}'})
                continue

            student = c.execute(
                "SELECT student_id, first_name, last_name FROM students WHERE student_id = ?",
                (student_id,)
            ).fetchone()
            if not student:
                skipped += 1
                results.append({'name': student_name, 'status': 'skipped',
                                 'detail': f'Student ID {student_id} not found in database'})
                continue

            full_name = f"{student['first_name']} {student['last_name']}"
            scores   = []
            warnings = []

            for col in outcome_cols:
                val = (row.get(col) or '').strip()
                if not val:
                    continue
                try:
                    score = int(round(float(val)))
                except ValueError:
                    continue
                code = parse_code(col)
                oid  = outcome_map.get(code)
                if oid is None:
                    warnings.append(f'outcome {code} not found')
                    continue
                scores.append((oid, max(0, min(MAX_SCORE, score))))

            if not scores:
                skipped += 1
                results.append({'name': full_name, 'status': 'skipped', 'detail': 'No scoreable outcomes in this row'})
                continue

            c.execute(
                "INSERT INTO attempts (student_id, class_id, attempt_date, assessment_title) VALUES (?, ?, ?, ?)",
                (student_id, class_id, attempt_date, assessment_title)
            )
            attempt_id = c.lastrowid

            for oid, score in scores:
                c.execute("INSERT INTO attempt_outcomes (attempt_id, outcome_id) VALUES (?, ?)", (attempt_id, oid))
                c.execute("INSERT INTO scoring_detail (attempt_outcome_id, score) VALUES (?, ?)", (c.lastrowid, score))

            imported += 1
            detail = f'{len(scores)} outcome{"s" if len(scores) != 1 else ""} imported'
            if warnings:
                detail += f' — warnings: {", ".join(warnings)}'
            results.append({'name': full_name, 'status': 'ok', 'detail': detail})

        conn.commit()
        conn.close()
        return render_template('import_marks.html',
            classes=classes, year_groups=year_groups,
            results=results, imported=imported, skipped=skipped,
            today=date.today().isoformat())

    conn.close()
    return render_template('import_marks.html',
        classes=classes, year_groups=year_groups,
        today=date.today().isoformat())


@bp.route('/api/students_by_class')
def api_students_by_class():
    class_id = request.args.get('class_id', type=int)
    if not class_id:
        return jsonify([])
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("""
        SELECT s.student_id AS id, s.first_name, s.last_name, s.year_group
        FROM students s
        JOIN student_classes sc ON s.student_id = sc.student_id
        WHERE sc.class_id = ?
        ORDER BY s.last_name, s.first_name
    """, (class_id,))
    students = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(students)


@bp.route('/api/outcomes')
def api_outcomes():
    q = request.args.get('q', '').strip()
    conn = get_db_connection()
    c = conn.cursor()
    if q:
        like = f'%{q}%'
        c.execute("""
            SELECT outcome_id AS id, outcome_code AS code,
                   outcome_name AS description,
                   CASE WHEN is_theoretical THEN 'Theoretical' ELSE 'Applied' END AS focus_type
            FROM outcomes
            WHERE outcome_code LIKE ? OR outcome_name LIKE ?
            LIMIT 20
        """, (like, like))
    else:
        c.execute("""
            SELECT outcome_id AS id, outcome_code AS code,
                   outcome_name AS description,
                   CASE WHEN is_theoretical THEN 'Theoretical' ELSE 'Applied' END AS focus_type
            FROM outcomes LIMIT 20
        """)
    results = [dict(r) for r in c.fetchall()]
    conn.close()
    return jsonify(results)

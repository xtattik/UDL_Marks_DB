"""Settings: students, classes, rosters, enrolment import, subjects and outcomes."""
import csv
import io
import sqlite3
from datetime import date

from flask import Blueprint, redirect, render_template, request, url_for

from .db import all_classes, get_db_connection

bp = Blueprint('admin', __name__)


@bp.route('/settings')
def settings():
    conn = get_db_connection()
    c = conn.cursor()
    student_count = c.execute("SELECT COUNT(*) FROM students").fetchone()[0]
    class_count   = c.execute("SELECT COUNT(*) FROM classes").fetchone()[0]
    subject_count = c.execute("SELECT COUNT(*) FROM subjects").fetchone()[0]
    conn.close()
    return render_template('settings.html',
        student_count=student_count, class_count=class_count, subject_count=subject_count)


@bp.route('/settings/students')
def manage_students():
    q   = request.args.get('q', '').strip()
    yr  = request.args.get('year', '').strip()
    where, params = [], []
    if q:
        like = f'%{q}%'
        where.append("(s.first_name LIKE ? OR s.last_name LIKE ? OR CAST(s.student_id AS TEXT) LIKE ?)")
        params += [like, like, like]
    if yr:
        where.append("s.year_group = ?")
        params.append(yr)

    conn = get_db_connection()
    c = conn.cursor()
    sql = """
        SELECT s.student_id, s.first_name, s.last_name, s.year_group, s.enrollment_date,
               COUNT(DISTINCT a.attempt_id) AS attempt_count
        FROM students s
        LEFT JOIN attempts a ON s.student_id = a.student_id
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " GROUP BY s.student_id ORDER BY s.last_name, s.first_name"
    c.execute(sql, params)
    students = c.fetchall()

    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]
    conn.close()
    return render_template('students_manage.html',
        students=students, year_groups=year_groups, q=q, current_year=yr)


@bp.route('/settings/students/new', methods=['GET', 'POST'])
def new_student():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]
    error = None

    if request.method == 'POST':
        try:
            student_id = int(request.form['student_id'])
            first_name = request.form['first_name'].strip()
            last_name  = request.form['last_name'].strip()
            year_group = request.form.get('year_group', '').strip() or None
            enrol_date = request.form.get('enrollment_date') or date.today().isoformat()
            if not first_name or not last_name:
                raise ValueError("First and last name are required.")
            c.execute(
                "INSERT INTO students (student_id, first_name, last_name, year_group, enrollment_date) VALUES (?,?,?,?,?)",
                (student_id, first_name, last_name, year_group, enrol_date)
            )
            conn.commit()
            conn.close()
            return redirect(url_for('admin.manage_students'))
        except sqlite3.IntegrityError:
            error = f"Student ID {request.form.get('student_id')} already exists."
        except (ValueError, TypeError) as e:
            error = str(e)

    conn.close()
    return render_template('student_form.html',
        year_groups=year_groups, mode='new', error=error,
        student=None, today=date.today().isoformat())


@bp.route('/settings/student/<int:student_id>/edit', methods=['GET', 'POST'])
def edit_student(student_id):
    conn = get_db_connection()
    c = conn.cursor()
    student = c.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
    if not student:
        conn.close()
        return "Student not found", 404

    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]
    error = None

    if request.method == 'POST':
        first_name = request.form['first_name'].strip()
        last_name  = request.form['last_name'].strip()
        year_group = request.form.get('year_group', '').strip() or None
        if not first_name or not last_name:
            error = "First and last name are required."
        else:
            c.execute(
                "UPDATE students SET first_name=?, last_name=?, year_group=? WHERE student_id=?",
                (first_name, last_name, year_group, student_id)
            )
            conn.commit()
            conn.close()
            return redirect(url_for('admin.manage_students'))

    conn.close()
    return render_template('student_form.html',
        year_groups=year_groups, mode='edit', error=error, student=student,
        today=date.today().isoformat())


@bp.route('/settings/students/import', methods=['GET', 'POST'])
def import_students():
    conn = get_db_connection()
    c = conn.cursor()
    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]

    if request.method == 'POST':
        uploaded = request.files.get('csv_file')
        if not uploaded:
            conn.close()
            return render_template('student_import.html', year_groups=year_groups,
                error='Please select a CSV file.')

        text   = uploaded.stream.read().decode('utf-8-sig')
        reader = csv.DictReader(io.StringIO(text))
        results, imported, updated, skipped = [], 0, 0, 0

        for row in reader:
            id_raw     = (row.get('student_id') or row.get('Student ID') or '').strip()
            first_name = (row.get('first_name') or row.get('First Name') or '').strip()
            last_name  = (row.get('last_name')  or row.get('Last Name')  or row.get('Surname') or '').strip()
            year_group = (row.get('year_group') or row.get('Year Group') or row.get('Year') or '').strip()
            if year_group and year_group.isdigit():
                year_group = f"Year {year_group}"
            year_group = year_group or None

            if not id_raw or not first_name or not last_name:
                skipped += 1
                results.append({'name': f"{first_name} {last_name}".strip() or '(blank)',
                                 'status': 'skipped', 'detail': 'Missing required field(s)'})
                continue
            try:
                student_id = int(id_raw)
            except ValueError:
                skipped += 1
                results.append({'name': f"{first_name} {last_name}", 'status': 'skipped',
                                 'detail': f'Invalid Student ID: {id_raw}'})
                continue

            existing = c.execute("SELECT 1 FROM students WHERE student_id=?", (student_id,)).fetchone()
            c.execute("""
                INSERT INTO students (student_id, first_name, last_name, year_group, enrollment_date)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(student_id) DO UPDATE SET
                    first_name = excluded.first_name,
                    last_name  = excluded.last_name,
                    year_group = excluded.year_group
            """, (student_id, first_name, last_name, year_group, date.today().isoformat()))

            if existing:
                updated += 1
                results.append({'name': f"{first_name} {last_name}", 'status': 'updated',
                                 'detail': f'ID {student_id} — record updated'})
            else:
                imported += 1
                results.append({'name': f"{first_name} {last_name}", 'status': 'ok',
                                 'detail': f'ID {student_id} — new student added'})

        conn.commit()
        conn.close()
        return render_template('student_import.html', year_groups=year_groups,
            results=results, imported=imported, updated=updated, skipped=skipped)

    conn.close()
    return render_template('student_import.html', year_groups=year_groups)


@bp.route('/settings/classes', methods=['GET', 'POST'])
def manage_classes():
    conn = get_db_connection()
    c = conn.cursor()
    error = None

    if request.method == 'POST':
        action     = request.form.get('action', 'add')
        subject_id = request.form.get('subject_id', '').strip()
        year_group = request.form.get('year_group', '').strip()
        class_code = request.form.get('class_code', '').strip() or None

        if action == 'add':
            if not subject_id or not year_group:
                error = "Subject and year group are required."
            else:
                stage = c.execute("""
                    SELECT sg.stage_id FROM stage_years sy
                    JOIN stages sg ON sy.stage_id = sg.stage_id
                    WHERE sy.year_group = ?
                """, (year_group,)).fetchone()
                if not stage:
                    error = f"No stage is configured for {year_group}."
                else:
                    try:
                        c.execute(
                            "INSERT INTO classes (subject_id, year_group, stage_id, class_code) VALUES (?,?,?,?)",
                            (int(subject_id), year_group, stage['stage_id'], class_code)
                        )
                        conn.commit()
                    except sqlite3.Error as e:
                        error = str(e)

        elif action == 'update_code':
            class_id   = request.form.get('class_id', '').strip()
            if class_id:
                c.execute("UPDATE classes SET class_code=? WHERE class_id=?",
                          (class_code, int(class_id)))
                conn.commit()

    classes = all_classes(c)
    c.execute("SELECT subject_id, subject_name FROM subjects ORDER BY subject_name")
    subjects = c.fetchall()
    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]
    conn.close()
    return render_template('classes_manage.html',
        classes=classes, subjects=subjects, year_groups=year_groups, error=error)


@bp.route('/settings/subjects', methods=['GET', 'POST'])
def manage_subjects():
    conn = get_db_connection()
    c = conn.cursor()
    error = None

    if request.method == 'POST':
        name = request.form.get('subject_name', '').strip()
        if not name:
            error = "Subject name is required."
        else:
            try:
                c.execute("INSERT INTO subjects (subject_name) VALUES (?)", (name,))
                conn.commit()
            except sqlite3.IntegrityError:
                error = f'"{name}" already exists.'

    c.execute("SELECT subject_id, subject_name FROM subjects ORDER BY subject_name")
    subjects = c.fetchall()
    conn.close()
    return render_template('subjects_manage.html', subjects=subjects, error=error)


@bp.route('/settings/class/<int:class_id>/roster', methods=['GET', 'POST'])
def class_roster(class_id):
    conn = get_db_connection()
    c = conn.cursor()

    cls = c.execute("""
        SELECT c.class_id,
               subj.subject_name || ' ' || c.year_group ||
                   CASE WHEN c.class_code IS NOT NULL AND c.class_code != ''
                        THEN ' (' || c.class_code || ')' ELSE '' END AS class_name,
               c.year_group, sg.stage_name
        FROM classes c
        JOIN subjects subj ON c.subject_id = subj.subject_id
        JOIN stages sg ON c.stage_id = sg.stage_id
        WHERE c.class_id = ?
    """, (class_id,)).fetchone()
    if not cls:
        conn.close()
        return "Class not found", 404

    if request.method == 'POST':
        action     = request.form.get('action')
        student_id = request.form.get('student_id', type=int)
        if action == 'add' and student_id:
            c.execute("INSERT OR IGNORE INTO student_classes (student_id, class_id) VALUES (?, ?)",
                      (student_id, class_id))
            conn.commit()
        elif action == 'remove' and student_id:
            c.execute("DELETE FROM student_classes WHERE student_id=? AND class_id=?",
                      (student_id, class_id))
            conn.commit()

    # Enrolled students
    c.execute("""
        SELECT s.student_id, s.first_name, s.last_name, s.year_group
        FROM students s
        JOIN student_classes sc ON s.student_id = sc.student_id
        WHERE sc.class_id = ?
        ORDER BY s.last_name, s.first_name
    """, (class_id,))
    enrolled = c.fetchall()
    enrolled_ids = {r['student_id'] for r in enrolled}

    # Search for students to add
    q = request.args.get('q', '').strip()
    search_results = []
    if q:
        like = f'%{q}%'
        c.execute("""
            SELECT student_id, first_name, last_name, year_group
            FROM students
            WHERE (first_name LIKE ? OR last_name LIKE ? OR CAST(student_id AS TEXT) LIKE ?)
            ORDER BY last_name, first_name
            LIMIT 30
        """, (like, like, like))
        search_results = [r for r in c.fetchall() if r['student_id'] not in enrolled_ids]

    conn.close()
    return render_template('class_roster.html',
        cls=cls, enrolled=enrolled, search_results=search_results, q=q)


@bp.route('/settings/outcomes', methods=['GET', 'POST'])
def manage_outcomes():
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("SELECT subject_id, subject_name FROM subjects ORDER BY subject_name")
    subjects = c.fetchall()
    c.execute("SELECT stage_id, stage_name FROM stages ORDER BY stage_id")
    stages = c.fetchall()

    error = None

    if request.method == 'POST':
        action = request.form.get('action')

        if action == 'update':
            oid        = request.form.get('outcome_id', type=int)
            subject_id = request.form.get('subject_id', '').strip() or None
            stage_id   = request.form.get('stage_id',   '').strip() or None
            if oid:
                c.execute(
                    "UPDATE outcomes SET subject_id=?, stage_id=? WHERE outcome_id=?",
                    (subject_id, stage_id, oid)
                )
                conn.commit()

        elif action == 'add':
            code       = request.form.get('outcome_code', '').strip().upper()
            name       = request.form.get('outcome_name', '').strip()
            focus      = request.form.get('is_theoretical', '1')
            subject_id = request.form.get('subject_id', '').strip() or None
            stage_id   = request.form.get('stage_id',   '').strip() or None
            if not code or not name:
                error = "Outcome code and description are required."
            else:
                try:
                    c.execute("""
                        INSERT INTO outcomes (outcome_code, outcome_name, is_theoretical, subject_id, stage_id)
                        VALUES (?, ?, ?, ?, ?)
                    """, (code, name, int(focus), subject_id, stage_id))
                    conn.commit()
                except sqlite3.IntegrityError:
                    error = f'Outcome code "{code}" already exists.'

    # Build filter
    f_subject = request.args.get('subject', '').strip()
    f_stage   = request.args.get('stage',   '').strip()
    f_unset   = request.args.get('unset', '')

    where, params = [], []
    if f_subject:
        where.append("o.subject_id = ?"); params.append(int(f_subject))
    if f_stage:
        where.append("o.stage_id = ?"); params.append(int(f_stage))
    if f_unset:
        where.append("(o.subject_id IS NULL OR o.stage_id IS NULL)")

    sql = """
        SELECT o.outcome_id, o.outcome_code, o.outcome_name, o.is_theoretical,
               o.subject_id, o.stage_id,
               subj.subject_name, sg.stage_name
        FROM outcomes o
        LEFT JOIN subjects subj ON o.subject_id = subj.subject_id
        LEFT JOIN stages   sg   ON o.stage_id   = sg.stage_id
    """
    if where:
        sql += " WHERE " + " AND ".join(where)
    sql += " ORDER BY o.outcome_code"
    c.execute(sql, params)
    outcomes = c.fetchall()

    unset_count = c.execute(
        "SELECT COUNT(*) FROM outcomes WHERE subject_id IS NULL OR stage_id IS NULL"
    ).fetchone()[0]

    conn.close()
    return render_template('outcomes_manage.html',
        outcomes=outcomes, subjects=subjects, stages=stages,
        f_subject=f_subject, f_stage=f_stage, f_unset=f_unset,
        unset_count=unset_count, error=error)


@bp.route('/settings/enrollments/import', methods=['GET', 'POST'])
def import_enrollments():
    """
    Bulk enroll students into classes from a CSV.
    Expected columns: student_id, subject_name, year_group, class_code (optional)
    One row = one student ↔ class pairing. Multiple rows per student are fine.
    Missing classes are created automatically so the import is self-contained.
    """
    conn = get_db_connection()
    c = conn.cursor()

    if request.method == 'POST':
        uploaded = request.files.get('csv_file')
        if not uploaded:
            conn.close()
            return render_template('enrollment_import.html',
                error='Please select a CSV file.')

        text   = uploaded.stream.read().decode('utf-8-sig')
        reader = csv.DictReader(io.StringIO(text))

        results  = []
        enrolled = 0
        skipped  = 0
        errors   = 0

        for row in reader:
            sid_raw  = (row.get('student_id') or row.get('Student ID') or '').strip()
            subj_raw = (row.get('subject_name') or row.get('subject') or row.get('Subject') or '').strip()
            yr_raw   = (row.get('year_group') or row.get('year') or row.get('Year Group') or row.get('Year') or '').strip()
            # Normalise bare numbers: "8" → "Year 8", "10" → "Year 10"
            if yr_raw.isdigit():
                yr_raw = f"Year {yr_raw}"
            code_raw = (row.get('class_code') or row.get('code') or row.get('Class Code') or '').strip() or None

            # Validate required fields
            if not sid_raw or not subj_raw or not yr_raw:
                errors += 1
                results.append({'label': f'{sid_raw or "?"} / {subj_raw or "?"} / {yr_raw or "?"}',
                                 'status': 'error', 'detail': 'Missing student_id, subject_name, or year_group'})
                continue

            try:
                student_id = int(sid_raw)
            except ValueError:
                errors += 1
                results.append({'label': sid_raw, 'status': 'error',
                                 'detail': f'Invalid student_id: {sid_raw}'})
                continue

            # Check student exists
            stu = c.execute("SELECT first_name, last_name FROM students WHERE student_id=?",
                            (student_id,)).fetchone()
            if not stu:
                errors += 1
                results.append({'label': f'ID {student_id}', 'status': 'error',
                                 'detail': f'Student {student_id} not found'})
                continue

            name = f"{stu['first_name']} {stu['last_name']}"

            # Resolve or create subject
            subj = c.execute("SELECT subject_id FROM subjects WHERE subject_name = ?",
                             (subj_raw,)).fetchone()
            if not subj:
                c.execute("INSERT INTO subjects (subject_name) VALUES (?)", (subj_raw,))
                subj_id = c.lastrowid
            else:
                subj_id = subj['subject_id']

            # Resolve stage from year_group
            stage_row = c.execute("""
                SELECT sy.stage_id FROM stage_years sy WHERE sy.year_group = ?
            """, (yr_raw,)).fetchone()
            if not stage_row:
                errors += 1
                results.append({'label': f'{name} → {subj_raw}',
                                 'status': 'error',
                                 'detail': f'Year group "{yr_raw}" not recognised — check stage configuration'})
                continue
            stage_id = stage_row['stage_id']

            # Resolve or create class
            cls = c.execute("""
                SELECT class_id FROM classes
                WHERE subject_id = ? AND year_group = ?
                  AND COALESCE(class_code,'') = COALESCE(?,'')
            """, (subj_id, yr_raw, code_raw)).fetchone()
            if not cls:
                c.execute(
                    "INSERT INTO classes (subject_id, year_group, stage_id, class_code) VALUES (?,?,?,?)",
                    (subj_id, yr_raw, stage_id, code_raw)
                )
                class_id = c.lastrowid
            else:
                class_id = cls['class_id']

            # Enroll
            existing = c.execute(
                "SELECT 1 FROM student_classes WHERE student_id=? AND class_id=?",
                (student_id, class_id)
            ).fetchone()
            c.execute("INSERT OR IGNORE INTO student_classes (student_id, class_id) VALUES (?,?)",
                      (student_id, class_id))

            class_label = f"{subj_raw} {yr_raw}" + (f" ({code_raw})" if code_raw else "")
            if existing:
                skipped += 1
                results.append({'label': f'{name} → {class_label}',
                                 'status': 'skipped', 'detail': 'Already enrolled'})
            else:
                enrolled += 1
                results.append({'label': f'{name} → {class_label}',
                                 'status': 'ok', 'detail': 'Enrolled'})

        conn.commit()
        conn.close()
        return render_template('enrollment_import.html',
            results=results, enrolled=enrolled, skipped=skipped, errors=errors)

    conn.close()
    return render_template('enrollment_import.html')

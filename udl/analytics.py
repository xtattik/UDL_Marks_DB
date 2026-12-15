"""Read-only views: dashboard, history, analytics, class heatmap, student progress, export."""
import csv
import io
from datetime import date

from flask import Blueprint, Response, render_template, request

from .db import all_classes, class_label_sql, get_db_connection
from .scoring import BANDS, DISCREPANCY_THRESHOLD, MAX_SCORE, score_band, sparkline_svg

bp = Blueprint('analytics', __name__)


@bp.route('/')
def index():
    conn = get_db_connection()
    c = conn.cursor()

    today = date.today().isoformat()
    c.execute("SELECT COUNT(*) FROM students")
    students = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM live_attempts")
    attempts = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM outcomes")
    outcomes_count = c.fetchone()[0]
    c.execute("SELECT COUNT(*) FROM live_attempts WHERE attempt_date = ?", (today,))
    today_count = c.fetchone()[0]

    c.execute(f"""
        SELECT a.attempt_id, a.assessment_title, a.attempt_date,
               s.student_id, s.first_name, s.last_name,
               {class_label_sql('c')} AS class_name
        FROM live_attempts a
        JOIN students s ON a.student_id = s.student_id
        LEFT JOIN classes c    ON a.class_id   = c.class_id
        LEFT JOIN subjects subj ON c.subject_id = subj.subject_id
        ORDER BY a.attempt_date DESC, a.attempt_id DESC
        LIMIT 8
    """)
    recent = c.fetchall()

    classes = all_classes(c)
    conn.close()

    return render_template('index.html',
        stats=dict(students=students, attempts=attempts,
                   outcomes=outcomes_count, today=today_count),
        recent=recent,
        classes=classes,
    )


@bp.route('/history')
def recent_entries():
    page = max(1, request.args.get('page', 1, type=int))
    per_page = 20
    offset = (page - 1) * per_page

    conn = get_db_connection()
    c = conn.cursor()

    c.execute("SELECT COUNT(*) FROM live_attempts")
    total = c.fetchone()[0]
    total_pages = max(1, (total + per_page - 1) // per_page)

    c.execute(f"""
        SELECT a.attempt_id, a.assessment_title, a.attempt_date,
               s.student_id, s.first_name, s.last_name,
               {class_label_sql('cl')} AS class_name,
               GROUP_CONCAT(o.outcome_code, ', ') AS outcomes
        FROM live_attempts a
        JOIN students s ON a.student_id = s.student_id
        LEFT JOIN classes cl   ON a.class_id   = cl.class_id
        LEFT JOIN subjects subj ON cl.subject_id = subj.subject_id
        LEFT JOIN attempt_outcomes ao ON a.attempt_id = ao.attempt_id
        LEFT JOIN outcomes o ON ao.outcome_id = o.outcome_id
        GROUP BY a.attempt_id
        ORDER BY a.attempt_date DESC, a.attempt_id DESC
        LIMIT ? OFFSET ?
    """, (per_page, offset))
    entries = c.fetchall()
    conn.close()

    return render_template('recent.html',
        entries=entries, page=page, total_pages=total_pages, total=total)


@bp.route('/student/<int:student_id>')
def student_progress(student_id):
    conn = get_db_connection()
    c = conn.cursor()

    c.execute("SELECT * FROM students WHERE student_id = ?", (student_id,))
    student = c.fetchone()
    if not student:
        conn.close()
        return "Student not found", 404

    subject_id = request.args.get('subject_id', type=int)
    stage = request.args.get('stage', '').strip()

    params = [student_id]
    extra = ""
    if subject_id:
        extra += " AND o.subject_id = ?"
        params.append(subject_id)
    if stage:
        extra += " AND sg.stage_name = ?"
        params.append(stage)

    c.execute(f"""
        SELECT o.outcome_id, o.outcome_code, o.outcome_name,
               a.attempt_date, a.assessment_title,
               sd.score, subj.subject_name, sg.stage_name
        FROM scoring_detail sd
        JOIN attempt_outcomes ao ON sd.attempt_outcome_id = ao.attempt_outcome_id
        JOIN outcomes o          ON ao.outcome_id         = o.outcome_id
        JOIN live_attempts a          ON ao.attempt_id         = a.attempt_id
        LEFT JOIN subjects subj  ON o.subject_id          = subj.subject_id
        LEFT JOIN stages   sg    ON o.stage_id            = sg.stage_id
        WHERE a.student_id = ?{extra}
        ORDER BY o.outcome_code, a.attempt_date
    """, params)
    rows = c.fetchall()

    outcome_data = {}
    for row in rows:
        oid = row['outcome_id']
        if oid not in outcome_data:
            outcome_data[oid] = dict(
                code=row['outcome_code'],
                name=row['outcome_name'],
                scores=[], dates=[], subjects=set(), stages=set(),
            )
        outcome_data[oid]['scores'].append(row['score'])
        outcome_data[oid]['dates'].append(row['attempt_date'])
        if row['subject_name']:
            outcome_data[oid]['subjects'].add(row['subject_name'])
        if row['stage_name']:
            outcome_data[oid]['stages'].add(row['stage_name'])

    outcome_list = []
    for oid, d in outcome_data.items():
        scores = d['scores']
        avg = round(sum(scores) / len(scores), 1)
        peak = max(scores)
        trend = ('▲' if scores[-1] > scores[-2] else '▼' if scores[-1] < scores[-2] else '—') if len(scores) > 1 else '—'
        band_label, band_css = score_band(peak)
        flagged = (peak - avg) > DISCREPANCY_THRESHOLD
        outcome_list.append(dict(
            code=d['code'], name=d['name'],
            subjects=', '.join(sorted(d['subjects'])),
            stages=', '.join(sorted(d['stages'])),
            avg=avg, peak=peak, count=len(scores),
            trend=trend,
            band_label=band_label, band_css=band_css,
            flagged=flagged,
            sparkline=sparkline_svg(scores),
        ))
    outcome_list.sort(key=lambda x: x['code'])

    # ── Coverage gaps ────────────────────────────────────────────────────────
    # Outcomes for this student's stage (derived from year_group) that have
    # never been assessed for them.  Subject filter applies; stage is implicit.
    gaps_params = [student_id, student_id]
    gaps_extra  = ""
    if subject_id:
        gaps_extra = " AND o.subject_id = ?"
        gaps_params.append(subject_id)

    c.execute(f"""
        SELECT o.outcome_id, o.outcome_code, o.outcome_name, o.is_theoretical,
               COALESCE(subj.subject_name, 'Unassigned') AS subject_name,
               COALESCE(sg.stage_name, '')               AS stage_name
        FROM outcomes o
        LEFT JOIN subjects subj ON o.subject_id = subj.subject_id
        LEFT JOIN stages   sg   ON o.stage_id   = sg.stage_id
        JOIN stage_years   sy   ON o.stage_id   = sy.stage_id
        WHERE sy.year_group = (SELECT year_group FROM students WHERE student_id = ?)
          AND o.outcome_id NOT IN (
              SELECT DISTINCT ao.outcome_id
              FROM attempt_outcomes ao
              JOIN live_attempts a ON ao.attempt_id = a.attempt_id
              WHERE a.student_id = ?
          )
        {gaps_extra}
        ORDER BY subj.subject_name, o.outcome_code
    """, gaps_params)
    gaps = c.fetchall()

    # ── Raw history (for audit trail / on-screen + export) ────────────────
    hist_params = [student_id]
    hist_extra  = ""
    if subject_id:
        hist_extra = " AND o.subject_id = ?"
        hist_params.append(subject_id)
    # stage filter intentionally omitted from history — show full record

    c.execute(f"""
        SELECT a.attempt_date, a.assessment_title,
               COALESCE(subj.subject_name, '') AS subject_name,
               CASE
                   WHEN cl.class_id IS NOT NULL THEN
                       {class_label_sql('cl')}
                   ELSE 'Cross-curricular'
               END AS class_name,
               o.outcome_code, o.outcome_name,
               CASE WHEN o.is_theoretical THEN 'Theoretical' ELSE 'Applied' END AS focus_type,
               COALESCE(t.title, '') AS topic_title,
               CASE ao.component WHEN 'knowledge' THEN 'Knowledge' WHEN 'application' THEN 'Application' ELSE '' END AS part,
               sd.score
        FROM scoring_detail sd
        JOIN attempt_outcomes ao ON sd.attempt_outcome_id = ao.attempt_outcome_id
        JOIN outcomes o          ON ao.outcome_id         = o.outcome_id
        JOIN live_attempts a          ON ao.attempt_id         = a.attempt_id
        LEFT JOIN topics   t     ON ao.topic_id           = t.topic_id
        LEFT JOIN classes  cl    ON a.class_id            = cl.class_id
        LEFT JOIN subjects subj  ON cl.subject_id         = subj.subject_id
        WHERE a.student_id = ?{hist_extra}
        ORDER BY a.attempt_date DESC, a.attempt_id DESC, o.outcome_code
    """, hist_params)
    history_rows = c.fetchall()

    c.execute("SELECT subject_id, subject_name FROM subjects ORDER BY subject_name")
    subjects = c.fetchall()
    c.execute("SELECT stage_name FROM stages ORDER BY stage_id")
    stages = [r[0] for r in c.fetchall()]

    conn.close()
    return render_template('student_progress.html',
        student=student,
        outcome_list=outcome_list,
        gaps=gaps,
        history_rows=history_rows,
        subjects=subjects, stages=stages,
        current_subject_id=subject_id,
        current_stage=stage,
        max_score=MAX_SCORE,
        bands=BANDS,
        discrepancy_threshold=DISCREPANCY_THRESHOLD,
    )


@bp.route('/analytics')
def analytics():
    conn = get_db_connection()
    c = conn.cursor()

    c.execute(f"""
        SELECT c.class_id,
               {class_label_sql('c')} AS class_name,
               subj.subject_name,
               c.year_group,
               sg.stage_name,
               COUNT(DISTINCT a.student_id) AS student_count,
               COUNT(a.attempt_id) AS attempt_count
        FROM classes c
        JOIN subjects subj ON c.subject_id = subj.subject_id
        JOIN stages sg ON c.stage_id = sg.stage_id
        LEFT JOIN live_attempts a ON c.class_id = a.class_id
        GROUP BY c.class_id
        ORDER BY c.year_group, subj.subject_name
    """)
    classes = c.fetchall()

    c.execute("""
        SELECT s.student_id,
               s.first_name || ' ' || s.last_name AS name,
               s.year_group,
               COALESCE(sg.stage_name, '') AS stage_name,
               COUNT(DISTINCT a.attempt_id) AS attempt_count
        FROM students s
        LEFT JOIN stage_years sy ON s.year_group = sy.year_group
        LEFT JOIN stages sg ON sy.stage_id = sg.stage_id
        LEFT JOIN live_attempts a ON s.student_id = a.student_id
        GROUP BY s.student_id
        ORDER BY s.last_name, s.first_name
    """)
    students = c.fetchall()

    c.execute("SELECT stage_name FROM stages ORDER BY stage_id")
    stages = [r[0] for r in c.fetchall()]

    c.execute("SELECT DISTINCT year_group FROM stage_years ORDER BY year_group")
    year_groups = [r[0] for r in c.fetchall()]

    c.execute("SELECT subject_id, subject_name FROM subjects ORDER BY subject_name")
    subjects = c.fetchall()

    c.execute("""
        SELECT sg.stage_name, sy.year_group
        FROM stage_years sy
        JOIN stages sg ON sy.stage_id = sg.stage_id
        ORDER BY sg.stage_id, sy.year_group
    """)
    stage_year_map = {}
    for row in c.fetchall():
        stage_year_map.setdefault(row[0], []).append(row[1])

    conn.close()

    return render_template('analytics.html', classes=classes, students=students,
                           stages=stages, year_groups=year_groups, subjects=subjects,
                           stage_year_map=stage_year_map)


@bp.route('/analytics/class/<int:class_id>')
def class_analytics(class_id):
    conn = get_db_connection()
    c = conn.cursor()

    c.execute(f"""
        SELECT c.class_id, c.subject_id, c.stage_id,
               {class_label_sql('c')} AS class_name
        FROM classes c
        JOIN subjects subj ON c.subject_id = subj.subject_id
        WHERE c.class_id = ?
    """, (class_id,))
    class_info = c.fetchone()
    if not class_info:
        conn.close()
        return "Class not found", 404

    subject_id = class_info['subject_id']
    stage_id   = class_info['stage_id']

    view_mode = request.args.get('view', 'peak')
    agg = 'MAX' if view_mode == 'peak' else 'AVG'

    # Include attempts directly assigned to this class, plus unclassified attempts
    # where the outcome belongs to this class's subject+stage and the student is enrolled here.
    c.execute(f"""
        SELECT s.student_id,
               s.first_name || ' ' || s.last_name AS student_name,
               o.outcome_id, o.outcome_code, o.outcome_name,
               {agg}(sd.score) AS avg_score,
               COUNT(sd.score) AS attempt_count
        FROM scoring_detail sd
        JOIN attempt_outcomes ao ON sd.attempt_outcome_id = ao.attempt_outcome_id
        JOIN outcomes o          ON ao.outcome_id         = o.outcome_id
        JOIN live_attempts a          ON ao.attempt_id         = a.attempt_id
        JOIN students s          ON a.student_id          = s.student_id
        WHERE (
            a.class_id = ?
            OR (
                a.class_id IS NULL
                AND o.subject_id = ?
                AND o.stage_id   = ?
                AND EXISTS (
                    SELECT 1 FROM student_classes sc
                    WHERE sc.student_id = a.student_id AND sc.class_id = ?
                )
            )
        )
        GROUP BY s.student_id, o.outcome_id
        ORDER BY o.outcome_code, s.last_name, s.first_name
    """, (class_id, subject_id, stage_id, class_id))
    rows = c.fetchall()

    students_map = {}   # student_id -> name
    outcomes_map = {}   # outcome_id -> (code, name)
    grid = {}           # (student_id, outcome_id) -> avg_score

    for row in rows:
        students_map[row['student_id']] = row['student_name']
        outcomes_map[row['outcome_id']] = (row['outcome_code'], row['outcome_name'])
        avg = round(row['avg_score'], 1)
        _, band_css = score_band(round(avg))
        grid[(row['student_id'], row['outcome_id'])] = (avg, row['attempt_count'], band_css)

    students_list = sorted(students_map.items(), key=lambda x: x[1])
    outcomes_list = sorted(outcomes_map.items(), key=lambda x: x[1][0])

    # Class averages per outcome
    _oid_scores = {}
    for (sid, oid), (avg, cnt, _css) in grid.items():
        _oid_scores.setdefault(oid, []).append(avg)
    outcome_avgs = {}
    for oid, vals in _oid_scores.items():
        avg = round(sum(vals) / len(vals), 1)
        _, band_css = score_band(round(avg))
        outcome_avgs[oid] = (avg, band_css)

    classes = all_classes(c)
    conn.close()

    return render_template('class_analytics.html',
        class_info=class_info,
        students=students_list,
        outcomes=outcomes_list,
        grid=grid,
        outcome_avgs=outcome_avgs,
        all_classes=classes,
        max_score=MAX_SCORE,
        view_mode=view_mode,
    )


@bp.route('/student/<int:student_id>/export')
def student_export(student_id):
    """Download the student's full assessment history as a CSV file."""
    subject_id = request.args.get('subject_id', type=int)

    conn = get_db_connection()
    c = conn.cursor()
    student = c.execute("SELECT * FROM students WHERE student_id = ?", (student_id,)).fetchone()
    if not student:
        conn.close()
        return "Student not found", 404

    params = [student_id]
    extra  = ""
    if subject_id:
        extra = " AND o.subject_id = ?"
        params.append(subject_id)

    c.execute(f"""
        SELECT a.attempt_date, a.assessment_title,
               COALESCE(subj.subject_name, '') AS subject_name,
               CASE
                   WHEN cl.class_id IS NOT NULL THEN
                       {class_label_sql('cl')}
                   ELSE 'Cross-curricular'
               END AS class_name,
               o.outcome_code, o.outcome_name,
               CASE WHEN o.is_theoretical THEN 'Theoretical' ELSE 'Applied' END AS focus_type,
               COALESCE(t.title, '') AS topic_title,
               CASE ao.component WHEN 'knowledge' THEN 'Knowledge' WHEN 'application' THEN 'Application' ELSE '' END AS part,
               sd.score
        FROM scoring_detail sd
        JOIN attempt_outcomes ao ON sd.attempt_outcome_id = ao.attempt_outcome_id
        JOIN outcomes o          ON ao.outcome_id         = o.outcome_id
        JOIN live_attempts a          ON ao.attempt_id         = a.attempt_id
        LEFT JOIN topics   t     ON ao.topic_id           = t.topic_id
        LEFT JOIN classes  cl    ON a.class_id            = cl.class_id
        LEFT JOIN subjects subj  ON cl.subject_id         = subj.subject_id
        WHERE a.student_id = ?{extra}
        ORDER BY a.attempt_date, a.attempt_id, o.outcome_code
    """, params)
    rows = c.fetchall()
    conn.close()

    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        'Date', 'Assessment Title', 'Subject', 'Class',
        'Outcome Code', 'Outcome Description', 'Type', 'Topic', 'Part',
        f'Score (/{MAX_SCORE})',
    ])
    for row in rows:
        writer.writerow([
            row['attempt_date'], row['assessment_title'],
            row['subject_name'], row['class_name'],
            row['outcome_code'], row['outcome_name'],
            row['focus_type'], row['topic_title'], row['part'], row['score'],
        ])

    name_slug = f"{student['last_name']}_{student['first_name']}"
    filename  = f"UDL_{name_slug}_assessment_history.csv"
    return Response(
        output.getvalue(),
        mimetype='text/csv',
        headers={'Content-Disposition': f'attachment; filename="{filename}"'},
    )

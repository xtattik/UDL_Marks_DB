"""Import marks files exported by the Rubric Tool Suite ("Export marks for the database").

Two steps, so nothing is ever saved silently:
  plan(conn, files)   reads the files and decides, per assessment and student, what would happen;
  apply(conn, plan)   saves the plan's new and changed marks in one transaction.

One file row = one student's mark on one criterion (outcome + topic + Knowledge/Application).
An assessment and student already in the database with the same marks is skipped; with different marks
(the teacher marked more or changed a mark, then exported again) it is replaced, and the preview says so.
"""
import csv
import io
from dataclasses import dataclass, field
from datetime import datetime

from .library import COMPONENTS, LEVELS

REQUIRED = ['assessment_id', 'assessment_title', 'assessment_date', 'subject', 'year_group', 'class_code',
            'student_id', 'first_name', 'last_name', 'rubric_set', 'outcome_code', 'topic_key', 'component',
            'level', 'score']


@dataclass
class Item:
    """Everything one export says about one student in one assessment."""
    assessment_uid: str
    student_id: int
    title: str
    date: str
    exported_at: str
    file: str
    csv_name: str
    class_key: tuple
    comment: str = ''
    marks: list = field(default_factory=list)   # dicts: outcome_id, topic_id, component, level, score, note, label
    status: str = 'new'                         # new | same | changed | error
    problems: list = field(default_factory=list)
    warnings: list = field(default_factory=list)
    db_name: str = ''
    class_id: int = None
    class_label: str = ''
    replaces: list = field(default_factory=list)


def is_suite_export(text):
    header = next(csv.reader(io.StringIO(text.lstrip('﻿'))), [])
    return 'assessment_id' in header and 'topic_key' in header


def _year(value):
    value = (value or '').strip()
    return f'Year {value}' if value.isdigit() else value


def _norm(name):
    return ' '.join((name or '').split()).casefold()


def _read(files):
    """[(name, text)] -> {(assessment_uid, student_id): Item}, [file problems]. The newest export of each student wins."""
    items, problems = {}, []
    for name, text in files:
        reader = csv.DictReader(io.StringIO(text.lstrip('﻿')))
        missing = [c for c in REQUIRED if c not in (reader.fieldnames or [])]
        if missing:
            problems.append(f"{name}: not a Rubric Tool Suite marks file (missing {', '.join(missing)})")
            continue
        found = {}
        for n, row in enumerate(reader, start=2):
            row = {k: (v or '').strip() for k, v in row.items() if k}
            try:
                sid = int(row['student_id'])
            except ValueError:
                problems.append(f"{name} row {n}: student number '{row['student_id']}' is not a number")
                continue
            key = (row['assessment_id'], sid)
            item = found.get(key)
            if item is None:
                item = found[key] = Item(row['assessment_id'], sid, row['assessment_title'], row['assessment_date'],
                                         row.get('exported_at', ''), name, f"{row['first_name']} {row['last_name']}",
                                         (row['subject'], _year(row['year_group']), row['class_code']),
                                         comment=row.get('comment', ''))
            item.marks.append({'code': row['outcome_code'], 'topic': row['topic_key'], 'set': row['rubric_set'],
                               'component': row['component'], 'level': row['level'], 'score': row['score'],
                               'note': row.get('evidence_note', ''), 'label': row.get('topic_title') or row['topic_key']})
        for key, item in found.items():
            current = items.get(key)
            if current is None or item.exported_at > current.exported_at:
                items[key] = item
    return items, problems


def _class(c, item):
    subject, year, code = item.class_key
    row = c.execute("""
        SELECT c.class_id FROM classes c JOIN subjects s ON s.subject_id = c.subject_id
        WHERE s.subject_name = ? AND c.year_group = ? AND COALESCE(c.class_code, '') = ?
    """, (subject, year, code)).fetchone()
    return row[0] if row else None


def _check(c, item):
    student = c.execute("SELECT first_name, last_name FROM students WHERE student_id = ?", (item.student_id,)).fetchone()
    if not student:
        item.problems.append(f'student number {item.student_id} is not in the database')
    else:
        item.db_name = f"{student[0]} {student[1]}"
        if _norm(item.db_name) != _norm(item.csv_name):
            item.problems.append(f"the file says {item.csv_name} but student {item.student_id} is {item.db_name}")
    subject, year, code = item.class_key
    item.class_label = f"{subject} {year}" + (f" ({code})" if code else '')
    item.class_id = _class(c, item)
    if item.class_id is None:
        item.warnings.append(f'class {item.class_label} is not in the database, so these marks are saved without a class')
    resolved, seen = [], set()
    for mark in item.marks:
        where = f"{mark['code']} {mark['label']}"
        outcome = c.execute("SELECT outcome_id FROM outcomes WHERE outcome_code = ?", (mark['code'],)).fetchone()
        topic = c.execute("SELECT topic_id FROM topics WHERE outcome_id = ? AND topic_key = ?",
                          (outcome[0], mark['topic'])).fetchone() if outcome else None
        if not outcome or not topic:
            item.problems.append(f"{where}: not in the database's rubrics (Settings > Rubric sets > update with '{mark['set']}')")
            continue
        if mark['component'] not in COMPONENTS:
            item.problems.append(f"{where}: part '{mark['component']}' should be knowledge or application")
            continue
        if mark['level'] not in LEVELS:
            item.problems.append(f"{where}: unknown level '{mark['level']}'")
            continue
        try:
            score = int(round(float(mark['score'])))
        except ValueError:
            item.problems.append(f"{where}: score '{mark['score']}' is not a number")
            continue
        if not 1 <= score <= 16:
            item.problems.append(f"{where}: score {score} is outside 1-16")
            continue
        key = (outcome[0], topic[0], mark['component'])
        if key in seen:
            continue
        seen.add(key)
        resolved.append({'outcome_id': outcome[0], 'topic_id': topic[0], 'component': mark['component'],
                         'level': mark['level'], 'score': score, 'note': mark['note'], 'label': where})
    item.marks = resolved
    if item.problems:
        item.status = 'error'
        return
    existing = c.execute("SELECT attempt_id, COALESCE(comment, '') FROM attempts WHERE assessment_uid = ? AND student_id = ?",
                         (item.assessment_uid, item.student_id)).fetchall()
    if not existing:
        item.status = 'new'
        return
    item.replaces = [r[0] for r in existing]
    stored = set()
    for attempt_id, _comment in existing:
        for r in c.execute("""
            SELECT ao.outcome_id, ao.topic_id, ao.component, ao.level, sd.score, COALESCE(ao.evidence_note, '')
            FROM attempt_outcomes ao JOIN scoring_detail sd ON sd.attempt_outcome_id = ao.attempt_outcome_id
            WHERE ao.attempt_id = ?""", (attempt_id,)):
            stored.add(tuple(r))
    incoming = {(m['outcome_id'], m['topic_id'], m['component'], m['level'], m['score'], m['note']) for m in item.marks}
    same_comment = len(existing) == 1 and existing[0][1] == item.comment
    item.status = 'same' if stored == incoming and same_comment else 'changed'


def plan(conn, files):
    """Work out what importing these files would do. Writes nothing. Returns (items, file problems)."""
    items, problems = _read(files)
    c = conn.cursor()
    for item in items.values():
        _check(c, item)
    ordered = sorted(items.values(), key=lambda i: (i.date, i.title, i.class_label, i.db_name or i.csv_name))
    return ordered, problems


def apply(conn, items):
    """Save every new and changed item. Returns counts. The caller's connection is committed here."""
    c = conn.cursor()
    now = datetime.now().isoformat(timespec='seconds')
    counts = {'new': 0, 'changed': 0, 'same': 0, 'error': 0}
    for item in items:
        counts[item.status] += 1
        if item.status not in ('new', 'changed'):
            continue
        for attempt_id in item.replaces:
            c.execute("DELETE FROM scoring_detail WHERE attempt_outcome_id IN (SELECT attempt_outcome_id FROM attempt_outcomes WHERE attempt_id = ?)", (attempt_id,))
            c.execute("DELETE FROM attempt_outcomes WHERE attempt_id = ?", (attempt_id,))
            c.execute("DELETE FROM attempts WHERE attempt_id = ?", (attempt_id,))
        c.execute("""INSERT INTO attempts (student_id, class_id, attempt_date, assessment_title, assessment_uid, comment, source_file, imported_at)
                     VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                  (item.student_id, item.class_id, item.date, item.title, item.assessment_uid, item.comment, item.file, now))
        attempt_id = c.lastrowid
        for mark in item.marks:
            c.execute("""INSERT INTO attempt_outcomes (attempt_id, outcome_id, topic_id, component, level, evidence_note)
                         VALUES (?, ?, ?, ?, ?, ?)""",
                      (attempt_id, mark['outcome_id'], mark['topic_id'], mark['component'], mark['level'], mark['note']))
            c.execute("INSERT INTO scoring_detail (attempt_outcome_id, score) VALUES (?, ?)", (c.lastrowid, mark['score']))
    conn.commit()
    return counts

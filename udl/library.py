"""Rubric library files (made by Marking_Tools/Rubric_Generator `rubrics.py library`): read and install them.

Installing a set creates or updates its subject, outcomes and topics. Nothing is ever deleted: a topic that
leaves the library keeps its stored marks. Outcome codes and topic keys are the permanent links to marks.
"""
import io
import json
import zipfile
from datetime import datetime

FORMAT = 'rubric-library'
LEVELS = ['emerging', 'developing', 'competent', 'proficient', 'mastery', 'extending']
COMPONENTS = ('knowledge', 'application')


class LibraryError(ValueError):
    pass


def read_uploads(files):
    """[(name, bytes)] of uploaded .json or .zip files -> ([set dicts], [problems])."""
    sets, problems = [], []
    for name, data in files:
        if name.lower().endswith('.zip'):
            try:
                with zipfile.ZipFile(io.BytesIO(data)) as zf:
                    inner = [(n, zf.read(n)) for n in zf.namelist() if n.lower().endswith('.json')]
            except zipfile.BadZipFile:
                problems.append(f'{name}: not a readable zip file')
                continue
            more, more_problems = read_uploads(inner)
            sets += more
            problems += more_problems
        elif name.lower().endswith('.json'):
            try:
                doc = json.loads(data.decode('utf-8-sig'))
                check_set(doc)
                sets.append(doc)
            except (UnicodeDecodeError, ValueError) as err:
                problems.append(f'{name}: {err}' if isinstance(err, LibraryError) else f'{name}: not a rubric set')
    return sets, problems


def check_set(doc):
    if not isinstance(doc, dict) or doc.get('format') != FORMAT:
        raise LibraryError('not a rubric set')
    for key in ('id', 'name', 'subject', 'stage', 'version', 'outcomes'):
        if not doc.get(key):
            raise LibraryError(f"rubric set is missing '{key}'")
    for outcome in doc['outcomes']:
        if not outcome.get('code') or not isinstance(outcome.get('topics'), list):
            raise LibraryError('an outcome has no code or topics')
        for topic in outcome['topics']:
            if not topic.get('key') or not topic.get('title'):
                raise LibraryError(f"a topic under {outcome['code']} has no key or title")


def _subject_id(c, name):
    row = c.execute("SELECT subject_id FROM subjects WHERE subject_name = ?", (name,)).fetchone()
    if row:
        return row[0]
    c.execute("INSERT INTO subjects (subject_name) VALUES (?)", (name,))
    return c.lastrowid


def install(conn, doc):
    """Install or update one rubric set. Returns 'added', 'updated' or 'unchanged'. Caller commits."""
    check_set(doc)
    c = conn.cursor()
    old = c.execute("SELECT version FROM rubric_sets WHERE set_id = ?", (doc['id'],)).fetchone()
    if old and old[0] == doc['version']:
        return 'unchanged'
    stage = c.execute("SELECT stage_id FROM stages WHERE stage_name = ?", (doc['stage'],)).fetchone()
    if not stage:
        raise LibraryError(f"{doc['name']}: the database has no {doc['stage']}")
    stage_id = stage[0]
    subject_id = _subject_id(c, doc['subject'])
    now = datetime.now().isoformat(timespec='seconds')
    c.execute("""
        INSERT INTO rubric_sets (set_id, name, subject_id, stage_id, version, generated, library_json, installed_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(set_id) DO UPDATE SET name = excluded.name, subject_id = excluded.subject_id,
            stage_id = excluded.stage_id, version = excluded.version, generated = excluded.generated,
            library_json = excluded.library_json, installed_at = excluded.installed_at
    """, (doc['id'], doc['name'], subject_id, stage_id, doc['version'], doc.get('generated'),
          json.dumps(doc, ensure_ascii=False), now))
    for outcome in doc['outcomes']:
        row = c.execute("SELECT outcome_id FROM outcomes WHERE outcome_code = ?", (outcome['code'],)).fetchone()
        if row:
            outcome_id = row[0]
            c.execute("UPDATE outcomes SET outcome_name = ?, subject_id = ?, stage_id = ? WHERE outcome_id = ?",
                      (outcome.get('statement') or outcome['code'], subject_id, stage_id, outcome_id))
        else:
            c.execute("INSERT INTO outcomes (outcome_code, outcome_name, is_theoretical, subject_id, stage_id) VALUES (?, ?, 1, ?, ?)",
                      (outcome['code'], outcome.get('statement') or outcome['code'], subject_id, stage_id))
            outcome_id = c.lastrowid
        for topic in outcome['topics']:
            c.execute("""
                INSERT INTO topics (outcome_id, topic_key, title, kind, set_id) VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(outcome_id, topic_key) DO UPDATE SET title = excluded.title, kind = excluded.kind,
                    set_id = excluded.set_id
            """, (outcome_id, topic['key'], topic['title'], topic.get('kind'), doc['id']))
    return 'updated' if old else 'added'

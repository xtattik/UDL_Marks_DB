import shutil
import sqlite3
from pathlib import Path

from helpers import q
from udl.db import MIGRATIONS, create_blank_database, migrate

LEGACY = Path(__file__).parent / 'fixtures' / 'legacy_v0.sqlite'
LATEST = len(MIGRATIONS)
COUNTED = ('students', 'classes', 'student_classes', 'outcomes', 'attempts',
           'attempt_outcomes', 'scoring_detail')


def counts(path):
    return {t: q(path, f"SELECT COUNT(*) FROM {t}")[0][0] for t in COUNTED}


def version(path):
    return int(q(path, "SELECT value FROM _meta WHERE key = 'schema_version'")[0][0])


def test_fresh_database_gets_full_schema(tmp_path):
    path = str(tmp_path / 'fresh.sqlite')
    assert migrate(path) == LATEST
    assert version(path) == LATEST
    assert q(path, "SELECT stage_name FROM stages ORDER BY stage_id") == \
        [('Stage 3',), ('Stage 4',), ('Stage 5',), ('Stage 6',)]
    assert 'class_code' in [r[1] for r in q(path, "PRAGMA table_info(classes)")]


def test_migrate_is_idempotent_and_skips_backup_when_nothing_pending(tmp_path):
    path = str(tmp_path / 'fresh.sqlite')
    migrate(path)
    calls = []
    assert migrate(path, before_migrate=lambda a, b: calls.append((a, b))) == LATEST
    assert calls == []


def test_fresh_database_does_not_request_backup(tmp_path):
    calls = []
    migrate(str(tmp_path / 'fresh.sqlite'), before_migrate=lambda a, b: calls.append((a, b)))
    assert calls == []


def test_legacy_database_upgrades_without_losing_anything(tmp_path):
    path = str(tmp_path / 'legacy.sqlite')
    shutil.copy(LEGACY, path)
    before = counts(path)
    calls = []
    migrate(path, before_migrate=lambda a, b: calls.append((a, b)))
    assert calls == [(0, LATEST)]
    assert counts(path) == before
    assert version(path) == LATEST
    assert 'class_id' in [r[1] for r in q(path, "PRAGMA table_info(attempts)")]


def test_dedupe_migration_merges_duplicate_classes(tmp_path):
    path = str(tmp_path / 'dupes.sqlite')
    migrate(path)
    conn = sqlite3.connect(path)
    conn.execute("INSERT INTO subjects (subject_name) VALUES ('Science')")
    conn.execute("INSERT INTO students (student_id, first_name, last_name, year_group) "
                 "VALUES (1, 'A', 'B', 'Year 7')")
    stage = conn.execute("SELECT stage_id FROM stages WHERE stage_name = 'Stage 4'").fetchone()[0]
    for _ in range(2):
        conn.execute("INSERT INTO classes (subject_id, year_group, stage_id) VALUES (1, 'Year 7', ?)", (stage,))
    conn.execute("INSERT INTO student_classes (student_id, class_id) VALUES (1, 2)")
    conn.execute("INSERT INTO attempts (student_id, class_id, attempt_date, assessment_title) "
                 "VALUES (1, 2, '2026-01-01', 'T')")
    conn.execute("UPDATE _meta SET value = '1' WHERE key = 'schema_version'")
    conn.commit()
    conn.close()

    migrate(path)
    assert q(path, "SELECT class_id FROM classes") == [(1,)]
    assert q(path, "SELECT class_id FROM student_classes") == [(1,)]
    assert q(path, "SELECT class_id FROM attempts") == [(1,)]


def test_create_blank_database_marks_it_seeded(tmp_path):
    path = str(tmp_path / 'blank.sqlite')
    create_blank_database(path)
    assert version(path) == LATEST
    assert q(path, "SELECT value FROM _meta WHERE key = 'seeded'") == [('true',)]
    assert q(path, "SELECT COUNT(*) FROM students") == [(0,)]


ROOT = Path(__file__).resolve().parent.parent


def test_live_attempts_view_exists_and_returns_attempts(app, db_path):
    assert q(db_path, "SELECT COUNT(*) FROM live_attempts") == [(6,)]


def test_report_modules_only_read_live_attempts():
    import re
    for module in ('analytics.py', 'admin.py'):
        source = (ROOT / 'udl' / module).read_text(encoding='utf-8')
        raw = re.findall(r'\b(?:FROM|JOIN)\s+attempts\b', source, flags=re.IGNORECASE)
        assert raw == [], f'{module} reads the raw attempts table: {raw}'

"""Database access: connections, schema setup and shared query helpers."""
import os
import sqlite3

from flask import current_app, g


BUSY_TIMEOUT_MS = 10_000  # how long a save waits for another teacher's save to finish


def connect(db_path, busy_timeout_ms=None):
    """Open the database with settings that are safe on a shared network drive.

    - journal_mode=DELETE: the classic rollback journal. WAL mode is unsafe on network drives.
    - isolation_level='IMMEDIATE': the write lock is taken at the first write in a request
      and held only until commit, so saves are short and never interleave.
    - busy timeout: a second writer waits rather than failing immediately.
    """
    timeout_ms = BUSY_TIMEOUT_MS if busy_timeout_ms is None else busy_timeout_ms
    conn = sqlite3.connect(db_path, timeout=timeout_ms / 1000, isolation_level='IMMEDIATE')
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = DELETE")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


def get_db_connection():
    """A connection for the current request. It is always released when the request ends."""
    path = current_app.config['DATABASE']
    if not os.path.exists(path):
        # sqlite3 would silently create a new, empty database here (e.g. the file was moved
        # or the shared drive dropped out mid-session). Fail instead; the app shows "not saved".
        raise sqlite3.OperationalError(f'database file not found: {path}')
    conn = connect(path, current_app.config.get('DB_BUSY_TIMEOUT_MS'))
    g.setdefault('db_connections', []).append(conn)
    return conn


def release_request_connections(exc=None):
    """Teardown hook: roll back and close anything a request left open, e.g. after a crash
    between its first write and commit, so a failed save can never keep the shared database locked."""
    for conn in g.pop('db_connections', []):
        try:
            conn.rollback()
            conn.close()
        except sqlite3.ProgrammingError:
            pass  # the route already closed it


# ── Migrations ───────────────────────────────────────────────────────────────
# Each migration runs exactly once, in its own transaction, and bumps
# _meta.schema_version. Never edit a released migration; add a new one.

def _m001_baseline(conn):
    """Schema as it stood before versioning. Safe on fresh and pre-versioning databases."""
    conn.execute("""
        CREATE TABLE IF NOT EXISTS stages (
            stage_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            stage_name TEXT UNIQUE NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS stage_years (
            stage_id   INTEGER NOT NULL,
            year_group TEXT    NOT NULL,
            PRIMARY KEY (stage_id, year_group),
            FOREIGN KEY (stage_id) REFERENCES stages(stage_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS students (
            student_id      INTEGER PRIMARY KEY,
            first_name      TEXT NOT NULL,
            last_name       TEXT NOT NULL,
            year_group      TEXT,
            enrollment_date DATE
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS subjects (
            subject_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_name TEXT UNIQUE NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS classes (
            class_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER NOT NULL,
            year_group TEXT    NOT NULL,
            stage_id   INTEGER NOT NULL,
            FOREIGN KEY (subject_id) REFERENCES subjects(subject_id),
            FOREIGN KEY (stage_id)   REFERENCES stages(stage_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS outcomes (
            outcome_id    INTEGER PRIMARY KEY AUTOINCREMENT,
            outcome_code  TEXT UNIQUE NOT NULL,
            outcome_name  TEXT NOT NULL,
            is_theoretical BOOLEAN NOT NULL DEFAULT 1,
            subject_id    INTEGER,
            stage_id      INTEGER,
            FOREIGN KEY (subject_id) REFERENCES subjects(subject_id),
            FOREIGN KEY (stage_id)   REFERENCES stages(stage_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS attempts (
            attempt_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id       INTEGER NOT NULL,
            class_id         INTEGER,
            attempt_date     DATE    NOT NULL,
            assessment_title TEXT    NOT NULL,
            FOREIGN KEY (student_id) REFERENCES students(student_id),
            FOREIGN KEY (class_id)   REFERENCES classes(class_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS attempt_outcomes (
            attempt_outcome_id INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_id         INTEGER NOT NULL,
            outcome_id         INTEGER NOT NULL,
            FOREIGN KEY (attempt_id) REFERENCES attempts(attempt_id),
            FOREIGN KEY (outcome_id) REFERENCES outcomes(outcome_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scoring_detail (
            scoring_detail_id  INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_outcome_id INTEGER NOT NULL,
            score              INTEGER NOT NULL,
            FOREIGN KEY (attempt_outcome_id) REFERENCES attempt_outcomes(attempt_outcome_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS student_classes (
            student_id INTEGER NOT NULL,
            class_id   INTEGER NOT NULL,
            PRIMARY KEY (student_id, class_id),
            FOREIGN KEY (student_id) REFERENCES students(student_id),
            FOREIGN KEY (class_id)   REFERENCES classes(class_id)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role          TEXT NOT NULL
        )
    """)

    # Columns added over time. Each fails harmlessly if already present.
    # (The old list also tried to DROP attempts.class_id; that has been removed on purpose.)
    for sql in (
        "ALTER TABLE students ADD COLUMN year_group TEXT",
        "ALTER TABLE classes  RENAME COLUMN grade_level TO year_group",
        "ALTER TABLE classes  ADD COLUMN stage_id   INTEGER REFERENCES stages(stage_id)",
        "ALTER TABLE classes  ADD COLUMN class_code TEXT",
        "ALTER TABLE outcomes ADD COLUMN subject_id INTEGER REFERENCES subjects(subject_id)",
        "ALTER TABLE outcomes ADD COLUMN stage_id   INTEGER REFERENCES stages(stage_id)",
    ):
        try:
            conn.execute(sql)
        except sqlite3.OperationalError:
            pass

    # Stage/year structure is curriculum config, not sample data.
    for stage_name, years in (('Stage 3', ('Year 5', 'Year 6')),
                              ('Stage 4', ('Year 7', 'Year 8')),
                              ('Stage 5', ('Year 9', 'Year 10'))):
        conn.execute("INSERT OR IGNORE INTO stages (stage_name) VALUES (?)", (stage_name,))
        stage_id = conn.execute("SELECT stage_id FROM stages WHERE stage_name = ?",
                                (stage_name,)).fetchone()[0]
        for year in years:
            conn.execute("INSERT OR IGNORE INTO stage_years (stage_id, year_group) VALUES (?, ?)",
                         (stage_id, year))

    # Databases that predate explicit rosters: derive enrolments from year group once.
    if conn.execute("SELECT COUNT(*) FROM student_classes").fetchone()[0] == 0:
        conn.execute("""
            INSERT OR IGNORE INTO student_classes (student_id, class_id)
            SELECT s.student_id, c.class_id
            FROM students s
            JOIN classes c ON s.year_group = c.year_group
            WHERE s.year_group IS NOT NULL
        """)


def _m002_dedupe_classes(conn):
    """Merge duplicate classes (same subject, year and code) created by old repeated seeding."""
    canonical = "SELECT MIN(class_id) FROM classes GROUP BY subject_id, year_group, COALESCE(class_code, '')"
    conn.execute(f"""
        INSERT OR IGNORE INTO student_classes (student_id, class_id)
        SELECT sc.student_id,
               (SELECT MIN(c2.class_id) FROM classes c2
                WHERE c2.subject_id = c1.subject_id
                  AND c2.year_group  = c1.year_group
                  AND COALESCE(c2.class_code, '') = COALESCE(c1.class_code, ''))
        FROM student_classes sc
        JOIN classes c1 ON c1.class_id = sc.class_id
        WHERE sc.class_id NOT IN ({canonical})
    """)
    conn.execute(f"DELETE FROM student_classes WHERE class_id NOT IN ({canonical})")
    conn.execute(f"""
        UPDATE attempts
        SET class_id = (
            SELECT MIN(c2.class_id) FROM classes c2
            WHERE c2.subject_id = (SELECT subject_id FROM classes WHERE class_id = attempts.class_id)
              AND c2.year_group  = (SELECT year_group  FROM classes WHERE class_id = attempts.class_id)
              AND COALESCE(c2.class_code, '') =
                  COALESCE((SELECT class_code FROM classes WHERE class_id = attempts.class_id), '')
        )
        WHERE class_id IS NOT NULL AND class_id NOT IN ({canonical})
    """)
    conn.execute(f"DELETE FROM classes WHERE class_id NOT IN ({canonical})")


def _m003_live_attempts_view(conn):
    """Every report reads attempts through this view, so hidden (soft-deleted) marks
    can be excluded in one place. Until soft delete exists it shows everything."""
    conn.execute("CREATE VIEW IF NOT EXISTS live_attempts AS SELECT * FROM attempts")


def _m004_rubric_suite(conn):
    """Rubric Tool Suite support: Stage 6, rubric sets and their topics, and marks stored as
    outcome -> topic -> Knowledge/Application with the level, evidence note and comment.
    Existing marks keep topic and component empty, meaning "whole outcome, part not recorded"."""
    conn.execute("INSERT OR IGNORE INTO stages (stage_name) VALUES ('Stage 6')")
    stage6 = conn.execute("SELECT stage_id FROM stages WHERE stage_name = 'Stage 6'").fetchone()[0]
    for year in ('Year 11', 'Year 12'):
        conn.execute("INSERT OR IGNORE INTO stage_years (stage_id, year_group) VALUES (?, ?)", (stage6, year))
    conn.execute("""
        CREATE TABLE IF NOT EXISTS rubric_sets (
            set_id       TEXT PRIMARY KEY,
            name         TEXT NOT NULL,
            subject_id   INTEGER REFERENCES subjects(subject_id),
            stage_id     INTEGER REFERENCES stages(stage_id),
            version      TEXT NOT NULL,
            generated    TEXT,
            library_json TEXT NOT NULL,
            installed_at TEXT NOT NULL
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS topics (
            topic_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            outcome_id INTEGER NOT NULL REFERENCES outcomes(outcome_id),
            topic_key  TEXT NOT NULL,
            title      TEXT NOT NULL,
            kind       TEXT,
            set_id     TEXT REFERENCES rubric_sets(set_id),
            UNIQUE (outcome_id, topic_key)
        )
    """)
    for sql in (
        "ALTER TABLE attempts ADD COLUMN assessment_uid TEXT",
        "ALTER TABLE attempts ADD COLUMN comment TEXT",
        "ALTER TABLE attempts ADD COLUMN source_file TEXT",
        "ALTER TABLE attempts ADD COLUMN imported_at TEXT",
        "ALTER TABLE attempt_outcomes ADD COLUMN topic_id INTEGER REFERENCES topics(topic_id)",
        "ALTER TABLE attempt_outcomes ADD COLUMN component TEXT",
        "ALTER TABLE attempt_outcomes ADD COLUMN level TEXT",
        "ALTER TABLE attempt_outcomes ADD COLUMN evidence_note TEXT",
    ):
        try:
            conn.execute(sql)
        except sqlite3.OperationalError:
            pass  # already there (a test or an earlier partial run added it)
    conn.execute("CREATE INDEX IF NOT EXISTS idx_attempts_assessment ON attempts (assessment_uid, student_id)")
    # The view is a snapshot of the column list: rebuild it so reports can see the new columns.
    conn.execute("DROP VIEW IF EXISTS live_attempts")
    conn.execute("CREATE VIEW live_attempts AS SELECT * FROM attempts")


MIGRATIONS = [_m001_baseline, _m002_dedupe_classes, _m003_live_attempts_view, _m004_rubric_suite]


def schema_version(conn):
    row = conn.execute("SELECT value FROM _meta WHERE key = 'schema_version'").fetchone()
    return int(row[0]) if row else 0


def migrate(db_path, before_migrate=None):
    """Bring the database up to the latest schema, creating it if needed. Returns the version.

    before_migrate(from_version, to_version) is called once before anything changes, but only
    when an existing database with data is about to be upgraded (used for pre-upgrade backups).
    Safe to run from two computers at once: each step re-checks the version under the write lock.
    """
    conn = sqlite3.connect(db_path, timeout=BUSY_TIMEOUT_MS / 1000, isolation_level=None)
    try:
        conn.execute("PRAGMA journal_mode = DELETE")
        conn.execute("CREATE TABLE IF NOT EXISTS _meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        current, target = schema_version(conn), len(MIGRATIONS)
        if current >= target:
            return current
        has_data = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'students'").fetchone()
        if before_migrate and has_data:
            before_migrate(current, target)
        conn.execute("PRAGMA foreign_keys = OFF")  # migrations may reshape linked tables
        for version in range(current + 1, target + 1):
            conn.execute("BEGIN IMMEDIATE")
            try:
                if schema_version(conn) >= version:  # another computer got here first
                    conn.execute("COMMIT")
                    continue
                MIGRATIONS[version - 1](conn)
                conn.execute(
                    "INSERT INTO _meta (key, value) VALUES ('schema_version', ?) "
                    "ON CONFLICT(key) DO UPDATE SET value = excluded.value", (str(version),))
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise
        return target
    finally:
        conn.close()


def create_blank_database(db_path):
    """A new empty database with the curriculum structure and no demo data."""
    migrate(db_path)
    conn = sqlite3.connect(db_path)
    conn.execute("INSERT OR IGNORE INTO _meta (key, value) VALUES ('seeded', 'true')")
    conn.commit()
    conn.close()


def all_classes(cursor):
    cursor.execute(f"""
        SELECT c.class_id,
               {class_label_sql('c')} AS class_name,
               subj.subject_name,
               c.year_group,
               sg.stage_name,
               c.class_code
        FROM classes c
        JOIN subjects subj ON c.subject_id = subj.subject_id
        JOIN stages   sg   ON c.stage_id   = sg.stage_id
        ORDER BY c.year_group, subj.subject_name, c.class_code
    """)
    return cursor.fetchall()


def class_label_sql(cls='c', subj='subj'):
    """SQL expression for a class's display name, e.g. 'Science Year 9 (9.1)'.

    `cls` and `subj` are the table aliases used in the calling query.
    """
    return (f"{subj}.subject_name || ' ' || {cls}.year_group || "
            f"CASE WHEN {cls}.class_code IS NOT NULL AND {cls}.class_code != '' "
            f"THEN ' (' || {cls}.class_code || ')' ELSE '' END")

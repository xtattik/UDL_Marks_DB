"""Database access: connections, schema setup and shared query helpers."""
import sqlite3

from flask import current_app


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
    return connect(current_app.config['DATABASE'], current_app.config.get('DB_BUSY_TIMEOUT_MS'))


def init_db(db_path):
    conn = connect(db_path)
    c = conn.cursor()

    c.execute("""
        CREATE TABLE IF NOT EXISTS stages (
            stage_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            stage_name TEXT UNIQUE NOT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS stage_years (
            stage_id   INTEGER NOT NULL,
            year_group TEXT    NOT NULL,
            PRIMARY KEY (stage_id, year_group),
            FOREIGN KEY (stage_id) REFERENCES stages(stage_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS students (
            student_id      INTEGER PRIMARY KEY,
            first_name      TEXT NOT NULL,
            last_name       TEXT NOT NULL,
            year_group      TEXT,
            enrollment_date DATE
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS subjects (
            subject_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_name TEXT UNIQUE NOT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS classes (
            class_id   INTEGER PRIMARY KEY AUTOINCREMENT,
            subject_id INTEGER NOT NULL,
            year_group TEXT    NOT NULL,
            stage_id   INTEGER NOT NULL,
            FOREIGN KEY (subject_id) REFERENCES subjects(subject_id),
            FOREIGN KEY (stage_id)   REFERENCES stages(stage_id)
        )
    """)
    c.execute("""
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
    c.execute("""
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
    c.execute("""
        CREATE TABLE IF NOT EXISTS attempt_outcomes (
            attempt_outcome_id INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_id         INTEGER NOT NULL,
            outcome_id         INTEGER NOT NULL,
            FOREIGN KEY (attempt_id) REFERENCES attempts(attempt_id),
            FOREIGN KEY (outcome_id) REFERENCES outcomes(outcome_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS scoring_detail (
            scoring_detail_id  INTEGER PRIMARY KEY AUTOINCREMENT,
            attempt_outcome_id INTEGER NOT NULL,
            score              INTEGER NOT NULL,
            FOREIGN KEY (attempt_outcome_id) REFERENCES attempt_outcomes(attempt_outcome_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS student_classes (
            student_id INTEGER NOT NULL,
            class_id   INTEGER NOT NULL,
            PRIMARY KEY (student_id, class_id),
            FOREIGN KEY (student_id) REFERENCES students(student_id),
            FOREIGN KEY (class_id)   REFERENCES classes(class_id)
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS users (
            user_id       INTEGER PRIMARY KEY AUTOINCREMENT,
            username      TEXT UNIQUE NOT NULL,
            password_hash TEXT NOT NULL,
            role          TEXT NOT NULL
        )
    """)
    c.execute("""
        CREATE TABLE IF NOT EXISTS _meta (
            key   TEXT PRIMARY KEY,
            value TEXT NOT NULL
        )
    """)

    # Migrate existing databases that predate these schema changes
    _migrations = [
        "ALTER TABLE students ADD COLUMN year_group TEXT",
        "ALTER TABLE classes  RENAME COLUMN grade_level TO year_group",
        "ALTER TABLE classes  ADD COLUMN stage_id   INTEGER REFERENCES stages(stage_id)",
        "ALTER TABLE classes  ADD COLUMN class_code TEXT",
        "ALTER TABLE outcomes ADD COLUMN subject_id INTEGER REFERENCES subjects(subject_id)",
        "ALTER TABLE outcomes ADD COLUMN stage_id   INTEGER REFERENCES stages(stage_id)",
        "ALTER TABLE attempts DROP COLUMN class_id",  # will fail gracefully — replaced by nullable below
    ]
    for sql in _migrations:
        try:
            c.execute(sql)
        except Exception:
            pass

    # Remove duplicate classes created by repeated seed_db() calls (keep lowest class_id per group).
    c.execute("PRAGMA foreign_keys = OFF")

    # student_classes has a PK on (student_id, class_id) so we can't UPDATE in place —
    # instead insert canonical rows first (OR IGNORE skips already-existing pairs),
    # then delete the non-canonical rows.
    c.execute("""
        INSERT OR IGNORE INTO student_classes (student_id, class_id)
        SELECT sc.student_id,
               (SELECT MIN(c2.class_id) FROM classes c2
                WHERE c2.subject_id = c1.subject_id
                  AND c2.year_group  = c1.year_group
                  AND COALESCE(c2.class_code,'') = COALESCE(c1.class_code,''))
        FROM student_classes sc
        JOIN classes c1 ON c1.class_id = sc.class_id
        WHERE sc.class_id NOT IN (
            SELECT MIN(class_id) FROM classes GROUP BY subject_id, year_group, COALESCE(class_code,'')
        )
    """)
    c.execute("""
        DELETE FROM student_classes
        WHERE class_id NOT IN (
            SELECT MIN(class_id) FROM classes GROUP BY subject_id, year_group, COALESCE(class_code,'')
        )
    """)

    # Remap attempts to canonical class_id (no PK issue here)
    c.execute("""
        UPDATE attempts
        SET class_id = (
            SELECT MIN(c2.class_id) FROM classes c2
            WHERE c2.subject_id = (SELECT subject_id FROM classes WHERE class_id = attempts.class_id)
              AND c2.year_group  = (SELECT year_group  FROM classes WHERE class_id = attempts.class_id)
              AND COALESCE(c2.class_code,'') =
                  COALESCE((SELECT class_code FROM classes WHERE class_id = attempts.class_id),'')
        )
        WHERE class_id IS NOT NULL
          AND class_id NOT IN (
            SELECT MIN(class_id) FROM classes GROUP BY subject_id, year_group, COALESCE(class_code,'')
        )
    """)

    c.execute("""
        DELETE FROM classes
        WHERE class_id NOT IN (
            SELECT MIN(class_id) FROM classes GROUP BY subject_id, year_group, COALESCE(class_code,'')
        )
    """)
    c.execute("PRAGMA foreign_keys = ON")

    # Stage/year structure is curriculum config, not sample data — always present.
    for _sn in ('Stage 3', 'Stage 4', 'Stage 5'):
        c.execute("INSERT OR IGNORE INTO stages (stage_name) VALUES (?)", (_sn,))
    for _sn, _years in [('Stage 3', ('Year 5','Year 6')),
                        ('Stage 4', ('Year 7','Year 8')),
                        ('Stage 5', ('Year 9','Year 10'))]:
        _row = c.execute("SELECT stage_id FROM stages WHERE stage_name=?", (_sn,)).fetchone()
        if _row:
            for _yr in _years:
                c.execute("INSERT OR IGNORE INTO stage_years (stage_id, year_group) VALUES (?,?)",
                          (_row['stage_id'], _yr))

    # One-time seed: if no explicit enrollments exist yet, derive them from year_group
    # so existing data keeps working before the roster is managed manually.
    existing = c.execute("SELECT COUNT(*) FROM student_classes").fetchone()[0]
    if existing == 0:
        c.execute("""
            INSERT OR IGNORE INTO student_classes (student_id, class_id)
            SELECT s.student_id, c.class_id
            FROM students s
            JOIN classes c ON s.year_group = c.year_group
            WHERE s.year_group IS NOT NULL
        """)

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

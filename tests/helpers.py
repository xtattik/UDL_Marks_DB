"""Shared test helpers: direct SQL access and a fixed set of demo attempts."""
import sqlite3

# (attempt_id, student_id, (subject, year) or None for cross-curricular, date, title, [(outcome_code, score)])
DEMO_ATTEMPTS = [
    (1, 10001, ('Science', 'Year 7'), '2026-03-02', 'Observation Prac', [('SC4-WS-01', 7), ('SC4-WS-02', 9)]),
    (2, 10001, ('Science', 'Year 7'), '2026-05-11', 'Pendulum Investigation', [('SC4-WS-01', 12), ('SC4-WS-03', 10)]),
    (3, 10002, ('Science', 'Year 7'), '2026-03-02', 'Observation Prac', [('SC4-WS-01', 4), ('SC4-WS-02', 6)]),
    (4, 10003, None, '2026-04-20', 'STEM Day', [('SC4-WS-05', 13)]),
    (5, 10011, ('Science', 'Year 9'), '2026-03-09', 'Evolution Task', [('SC5-GEV-01', 11), ('SC5-WS-04', 8)]),
    (6, 10011, ('Science', 'Year 9'), '2026-06-01', 'Evolution Retest', [('SC5-GEV-01', 16)]),
]


def q(db_path, sql, args=()):
    """Run one query against the test database and return all rows as tuples."""
    conn = sqlite3.connect(db_path)
    try:
        return conn.execute(sql, args).fetchall()
    finally:
        conn.close()


def class_id(db_path, subject, year):
    return q(db_path, """
        SELECT c.class_id FROM classes c JOIN subjects s ON s.subject_id = c.subject_id
        WHERE s.subject_name = ? AND c.year_group = ?
    """, (subject, year))[0][0]


def outcome_id(db_path, code):
    return q(db_path, "SELECT outcome_id FROM outcomes WHERE outcome_code = ?", (code,))[0][0]


def add_demo_attempts(db_path):
    """Insert DEMO_ATTEMPTS with raw SQL so the data is identical before and after refactors."""
    conn = sqlite3.connect(db_path)
    try:
        for aid, sid, cls, day, title, scores in DEMO_ATTEMPTS:
            cid = class_id(db_path, *cls) if cls else None
            conn.execute(
                "INSERT INTO attempts (attempt_id, student_id, class_id, attempt_date, assessment_title) "
                "VALUES (?, ?, ?, ?, ?)", (aid, sid, cid, day, title))
            for code, score in scores:
                cur = conn.execute("INSERT INTO attempt_outcomes (attempt_id, outcome_id) VALUES (?, ?)",
                                   (aid, outcome_id(db_path, code)))
                conn.execute("INSERT INTO scoring_detail (attempt_outcome_id, score) VALUES (?, ?)",
                             (cur.lastrowid, score))
        conn.commit()
    finally:
        conn.close()

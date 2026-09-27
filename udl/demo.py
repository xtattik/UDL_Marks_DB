"""Demo data for development and tests. Load it with:  python -m udl.demo [db_path]"""
from .db import connect, migrate


def seed_demo(db_path):
    """Add sample subjects, outcomes, students and classes. Does nothing if already seeded."""
    conn = connect(db_path)
    c = conn.cursor()

    # Skip if already seeded — checked via _meta flag so release installs stay blank.
    if c.execute("SELECT COUNT(*) FROM _meta WHERE key='seeded'").fetchone()[0]:
        conn.close()
        return

    for name in ('Mathematics', 'Science', 'English'):
        c.execute("INSERT OR IGNORE INTO subjects (subject_name) VALUES (?)", (name,))

    sci_id   = c.execute("SELECT subject_id FROM subjects WHERE subject_name = 'Science'").fetchone()['subject_id']
    stage4   = c.execute("SELECT stage_id  FROM stages  WHERE stage_name  = 'Stage 4'").fetchone()['stage_id']
    stage5   = c.execute("SELECT stage_id  FROM stages  WHERE stage_name  = 'Stage 5'").fetchone()['stage_id']

    outcomes = [
        ('SC4-WS-01', 'Observing — uses appropriate instruments and techniques to make and record observations',               1, sci_id, stage4),
        ('SC4-WS-02', 'Predicting/Questioning — formulates questions or hypotheses based on observations',                     1, sci_id, stage4),
        ('SC4-WS-03', 'Planning — designs and conducts investigations to collect valid and reliable data',                     1, sci_id, stage4),
        ('SC4-WS-04', 'Processing and Analysing — processes data and proposes evidence-based explanations',                    0, sci_id, stage4),
        ('SC4-WS-05', 'Communicating — communicates scientific understanding using appropriate representations',               0, sci_id, stage4),
        ('SC4-GEV-01','Genetics & evolutionary change — describes and explains how species change over time',                  1, sci_id, stage4),
        ('SC5-WS-01', 'Observing — selects and uses instruments independently; records data with precision',                   1, sci_id, stage5),
        ('SC5-WS-02', 'Predicting/Questioning — formulates testable questions with clearly defined variables',                 1, sci_id, stage5),
        ('SC5-WS-03', 'Planning — designs controlled investigations justifying choices of equipment and method',               1, sci_id, stage5),
        ('SC5-WS-04', 'Processing and Analysing — analyses data critically; identifies trends and anomalies',                  0, sci_id, stage5),
        ('SC5-WS-05', 'Communicating — selects and applies appropriate scientific representations for audience',               0, sci_id, stage5),
        ('SC5-GEV-01','Genetics & evolutionary change — evaluates evidence for evolution using multiple sources',              1, sci_id, stage5),
    ]
    c.executemany(
        "INSERT OR IGNORE INTO outcomes (outcome_code, outcome_name, is_theoretical, subject_id, stage_id) VALUES (?, ?, ?, ?, ?)",
        outcomes
    )

    students = [
        (10001, 'Alex',   'Smith',      'Year 7', '2024-01-15'),
        (10002, 'Blake',  'Johnson',    'Year 7', '2024-01-15'),
        (10003, 'Casey',  'Williams',   'Year 7', '2024-01-15'),
        (10004, 'Dana',   'Brown',      'Year 7', '2024-01-15'),
        (10005, 'Ellis',  'Jones',      'Year 7', '2024-01-15'),
        (10006, 'Finley', 'Garcia',     'Year 8', '2023-01-15'),
        (10007, 'Gray',   'Miller',     'Year 8', '2023-01-15'),
        (10008, 'Harper', 'Davis',      'Year 8', '2023-01-15'),
        (10009, 'Indigo', 'Rodriguez',  'Year 8', '2023-01-15'),
        (10010, 'Jordan', 'Martinez',   'Year 8', '2023-01-15'),
        (10011, 'Kai',    'Hernandez',  'Year 9', '2022-01-15'),
        (10012, 'Liam',   'Lopez',      'Year 9', '2022-01-15'),
        (10013, 'Morgan', 'Gonzalez',   'Year 9', '2022-01-15'),
        (10014, 'Noah',   'Wilson',     'Year 9', '2022-01-15'),
        (10015, 'Olivia', 'Anderson',   'Year 9', '2022-01-15'),
        (10016, 'Parker', 'Thomas',     'Year 10','2021-01-15'),
        (10017, 'Quinn',  'Taylor',     'Year 10','2021-01-15'),
        (10018, 'Riley',  'Moore',      'Year 10','2021-01-15'),
        (10019, 'Sam',    'Jackson',    'Year 10','2021-01-15'),
        (10020, 'Taylor', 'Martin',     'Year 10','2021-01-15'),
    ]
    c.executemany(
        "INSERT OR IGNORE INTO students (student_id, first_name, last_name, year_group, enrollment_date) VALUES (?, ?, ?, ?, ?)",
        students
    )

    # One class per subject at Stage 4 (Year 7) and Stage 5 (Year 9)
    math_id = c.execute("SELECT subject_id FROM subjects WHERE subject_name = 'Mathematics'").fetchone()['subject_id']
    eng_id  = c.execute("SELECT subject_id FROM subjects WHERE subject_name = 'English'").fetchone()['subject_id']
    for subj_id in (math_id, sci_id, eng_id):
        c.execute(
            "INSERT OR IGNORE INTO classes (subject_id, year_group, stage_id) VALUES (?, ?, ?)",
            (subj_id, 'Year 7', stage4)
        )
        c.execute(
            "INSERT OR IGNORE INTO classes (subject_id, year_group, stage_id) VALUES (?, ?, ?)",
            (subj_id, 'Year 9', stage5)
        )

    c.execute(
        "INSERT OR IGNORE INTO users (username, password_hash, role) VALUES (?, ?, ?)",
        ('admin', 'placeholder', 'teacher')
    )


    # Enrol demo students in their year group's classes (the app used to do this on next start).
    c.execute("""
        INSERT OR IGNORE INTO student_classes (student_id, class_id)
        SELECT s.student_id, c.class_id
        FROM students s
        JOIN classes c ON s.year_group = c.year_group
        WHERE s.year_group IS NOT NULL
    """)
    c.execute("INSERT OR IGNORE INTO _meta (key, value) VALUES ('seeded', 'true')")
    conn.commit()
    conn.close()


if __name__ == '__main__':
    import sys
    from . import DEFAULT_DB_PATH
    path = sys.argv[1] if len(sys.argv) > 1 else str(DEFAULT_DB_PATH)
    migrate(path)
    seed_demo(path)
    print(f'Demo data loaded into {path}')

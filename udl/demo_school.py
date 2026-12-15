"""Make a made-up school for demonstrations and training. No real student data.

    python -m udl.demo_school <rubric library folder> <output folder>

Writes into the output folder:
  class-lists.csv        made-up students in Science Year 7, Science Year 9 and Physics Year 11 classes
                         (import it into the database, then into the Rubric Tool Suite)
  marks-inbox/*.csv      marks files as the Rubric Tool Suite exports them, for two assessments per class,
                         so the database's reports have something to show
"""
import csv
import json
import random
import sys
from datetime import date, timedelta
from pathlib import Path

FIRST = ['Ava', 'Liam', 'Mia', 'Noah', 'Isla', 'Oliver', 'Zoe', 'Leo', 'Ruby', 'Jack', 'Chloe', 'Ethan', 'Grace', 'Lucas',
         'Ella', 'Henry', 'Sienna', 'Mason', 'Amelia', 'Hugo', 'Willow', 'Archie', 'Matilda', 'Xavier', 'Ivy', 'Kai']
LAST = ['Nguyen', 'Smith', 'Patel', 'Brown', 'Wilson', 'Taylor', 'Lee', 'Martin', 'Kelly', 'Singh', 'Walker', 'Harris',
        'Chen', 'Murphy', 'Ryan', 'Ali', 'Thompson', 'White', 'Khan', 'Jones', 'Clarke', 'Wong', 'Evans', 'Rossi', 'Cook', 'Park']
LEVELS = ['emerging', 'developing', 'competent', 'proficient', 'mastery', 'extending']
SCALE = {'emerging': [1, 2, 3], 'developing': [4, 5, 6], 'competent': [7, 8, 9],
         'proficient': [10, 11, 12], 'mastery': [13, 14, 15], 'extending': [16, 16, 16]}
CLASSES = [  # subject, year, class code, rubric set, students
    ('Science', 7, '7.1', 'science-stage-4', 24),
    ('Science', 9, '9.2', 'science-stage-5', 22),
    ('Physics', 11, '11PHY', 'physics-year-11', 16),
    ('Mathematics', 8, '8M1', 'mathematics-stage-4', 24),
]
MARK_COLUMNS = ['assessment_id', 'assessment_title', 'assessment_date', 'subject', 'year_group', 'class_code',
                'student_id', 'first_name', 'last_name', 'rubric_set', 'outcome_code', 'topic_key', 'topic_title',
                'component', 'level', 'score', 'evidence_note', 'comment', 'exported_at']


def make(library_dir, out_dir, seed=2027):
    rng = random.Random(seed)
    out = Path(out_dir)
    (out / 'marks-inbox').mkdir(parents=True, exist_ok=True)
    sets = {}
    for path in Path(library_dir).glob('*.json'):
        doc = json.loads(path.read_text(encoding='utf-8'))
        if doc.get('format') == 'rubric-library':
            sets[doc['id']] = doc
    next_id = 990001
    rows, classes = [], []
    for subject, year, code, set_id, size in CLASSES:
        names = rng.sample([(f, l) for f in FIRST for l in LAST], size)
        students = []
        for first, last in names:
            students.append({'student_id': next_id, 'first_name': first, 'last_name': last, 'ability': rng.gauss(2.4, 0.9)})
            rows.append([next_id, first, last, year, subject, code])
            next_id += 1
        classes.append((subject, year, code, set_id, students))
    with open(out / 'class-lists.csv', 'w', newline='', encoding='utf-8') as f:
        writer = csv.writer(f)
        writer.writerow(['student_id', 'first_name', 'last_name', 'year_group', 'subject', 'class_code'])
        writer.writerows(rows)

    written = []
    for subject, year, code, set_id, students in classes:
        rubric = sets.get(set_id)
        if not rubric:
            print(f'no {set_id}.json in {library_dir}: skipped marks for {subject} {year}', file=sys.stderr)
            continue
        content = [(o, t) for o in rubric['outcomes'] if o['kind'] == 'content' for t in o['topics']]
        skills = [(o, t) for o in rubric['outcomes'] if o['kind'] == 'skill' for t in o['topics']]
        for n, when in enumerate((date(2027, 3, 5), date(2027, 6, 11))):
            picks = content[n * 2:n * 2 + 2] + skills[n:n + 1]
            title = f"{'Term 1' if n == 0 else 'Term 2'} {subject} task"
            uid = f'demo-{set_id}-{n + 1}'
            lines = []
            for s in students:
                if rng.random() < 0.06:
                    continue  # absent: no marks
                growth = 0.5 * n
                for outcome, topic in picks:
                    for component in ('knowledge', 'application'):
                        raw = s['ability'] + growth + rng.gauss(0, 0.6) - (0.3 if component == 'application' else 0)
                        index = max(0, min(5, int(round(raw))))
                        level = LEVELS[index]
                        score = SCALE[level][rng.choice([0, 1, 1, 2]) if level != 'extending' else 1]
                        lines.append([uid, title, when.isoformat(), subject, year, code, s['student_id'], s['first_name'],
                                      s['last_name'], set_id, outcome['code'], topic['key'], topic['title'], component, level,
                                      score, '', f"Made-up comment for {s['first_name']}.",
                                      (when + timedelta(days=3)).isoformat() + 'T16:00:00'])
            path = out / 'marks-inbox' / f'{uid}.csv'
            with open(path, 'w', newline='', encoding='utf-8-sig') as f:
                writer = csv.writer(f)
                writer.writerow(MARK_COLUMNS)
                writer.writerows(lines)
            written.append(path)
    return out / 'class-lists.csv', written


if __name__ == '__main__':
    if len(sys.argv) != 3:
        print(__doc__.strip(), file=sys.stderr)
        sys.exit(1)
    class_file, marks = make(sys.argv[1], sys.argv[2])
    print(f'wrote {class_file}')
    for path in marks:
        print(f'wrote {path}')

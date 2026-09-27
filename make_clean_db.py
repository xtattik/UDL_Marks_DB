"""
Creates a clean distribution database.
Schema + stage/year structure only — no sample subjects, students, or outcomes.
The 'seeded' flag prevents sample data loading.

Usage: python make_clean_db.py [output_path]
"""
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from udl import db  # noqa: E402

db_path = sys.argv[1] if len(sys.argv) > 1 else 'udl_marks_db.sqlite'

if os.path.exists(db_path):
    os.remove(db_path)

db.create_blank_database(db_path)

print(f"Clean database created: {db_path}")

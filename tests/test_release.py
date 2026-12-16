import subprocess
import sys
from pathlib import Path

from helpers import q

ROOT = Path(__file__).resolve().parent.parent


def test_make_clean_db_creates_empty_structured_database(tmp_path):
    target = tmp_path / 'clean.sqlite'
    subprocess.run([sys.executable, str(ROOT / 'make_clean_db.py'), str(target)],
                   check=True, cwd=tmp_path)
    assert q(str(target), "SELECT COUNT(*) FROM stages") == [(4,)]
    assert q(str(target), "SELECT COUNT(*) FROM students") == [(0,)]
    assert q(str(target), "SELECT value FROM _meta WHERE key = 'seeded'") == [('true',)]


def test_release_build_copies_the_package():
    script = (ROOT / 'build_release.bat').read_text(encoding='utf-8')
    assert 'xcopy /e /i /q /y udl' in script
    assert '-m pip install -r requirements.txt' in script

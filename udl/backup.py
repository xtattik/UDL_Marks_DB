"""Backups of the database file, kept in a 'backups' folder beside it.

- daily: the first time the app is used each day (the last 14 are kept)
- monthly: the first time it is used each month (the last 12 are kept)
- manual: Settings > Backups > Back up now (all are kept)

Copies use SQLite's backup API, so a backup is consistent even while someone else is saving.
"""
import os
import sqlite3
from datetime import date, datetime
from pathlib import Path

KEEP = {'daily': 14, 'monthly': 12}


def backup_dir(db_path):
    return Path(db_path).resolve().parent / 'backups'


def _copy(db_path, target):
    if not os.path.exists(db_path):  # sqlite3 would quietly create an empty database here
        raise FileNotFoundError(f'database file not found: {db_path}')
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix('.partial')
    src = sqlite3.connect(db_path, timeout=10)
    try:
        dst = sqlite3.connect(tmp)
        try:
            src.backup(dst)
        finally:
            dst.close()
    finally:
        src.close()
    os.replace(tmp, target)
    return target


def _prune(folder, kind):
    files = sorted(folder.glob(f'udl-marks-{kind}-*.sqlite'))
    for old in files[:-KEEP[kind]] if len(files) > KEEP[kind] else []:
        old.unlink()


def scheduled(db_path, today=None):
    """Make today's daily and this month's monthly backup if they do not exist yet. Returns the files made."""
    today = today or date.today()
    folder = backup_dir(db_path)
    made = []
    for kind, stamp in (('daily', today.isoformat()), ('monthly', today.strftime('%Y-%m'))):
        target = folder / f'udl-marks-{kind}-{stamp}.sqlite'
        if not target.exists():
            made.append(_copy(db_path, target))
            _prune(folder, kind)
    return made


def manual(db_path, now=None):
    stamp = (now or datetime.now()).strftime('%Y-%m-%d-%H%M%S')
    return _copy(db_path, backup_dir(db_path) / f'udl-marks-manual-{stamp}.sqlite')


def listing(db_path):
    folder = backup_dir(db_path)
    if not folder.exists():
        return []
    return [{'name': p.name, 'size_kb': round(p.stat().st_size / 1024), 'modified': datetime.fromtimestamp(p.stat().st_mtime)}
            for p in sorted(folder.glob('udl-marks-*.sqlite'), key=lambda p: p.stat().st_mtime, reverse=True)]

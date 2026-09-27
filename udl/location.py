"""Refuse to open the database from places where SQLite files get corrupted.

OneDrive-synced folders keep a copy per computer and merge whole files; SharePoint mapped as a
WebDAV drive has no proper file locking. A normal Windows file share (\\\\server\\share) is fine.
"""
import os
import re
import sys

WEBDAV_MARKERS = ('@ssl', 'davwwwroot', '.sharepoint.com')


def resolve_unc(path):
    """Return the network target behind a mapped drive letter (W:\\x -> \\\\server\\share\\x).

    Local drives, non-Windows systems and failed lookups return the absolute path unchanged.
    """
    path = os.path.abspath(path)
    drive, rest = os.path.splitdrive(path)
    if sys.platform != 'win32' or not re.fullmatch(r'[A-Za-z]:', drive):
        return path
    import ctypes
    from ctypes import wintypes
    buf = ctypes.create_unicode_buffer(1024)
    size = wintypes.DWORD(len(buf))
    if ctypes.windll.mpr.WNetGetConnectionW(drive, buf, ctypes.byref(size)) != 0:
        return path  # not a mapped network drive
    return buf.value.rstrip('\\') + rest


def unsafe_location_reason(db_path, env=None, resolver=resolve_unc):
    """Return a plain-English explanation if db_path is unsafe, otherwise None."""
    env = os.environ if env is None else env
    local = os.path.normcase(os.path.abspath(db_path))
    for key, value in env.items():
        if key.upper().startswith('ONEDRIVE') and value:
            root = os.path.normcase(os.path.abspath(value)).rstrip('\\/')
            if local == root or local.startswith(root + os.sep):
                return (f'The database is inside a OneDrive-synced folder ({value}). OneDrive keeps a '
                        'separate copy on each computer and merges them, which corrupts databases and '
                        'loses marks. Move the whole UDL Marks DB folder to the school network drive '
                        'and start it from there.')
    target = resolver(db_path)
    if any(marker in target.lower() for marker in WEBDAV_MARKERS):
        return (f'The database is on a SharePoint web location ({target}). That kind of drive '
                'cannot safely hold a database. Put the UDL Marks DB folder on a normal school '
                'network share instead (ask IT if unsure).')
    return None

# UDL_Marks_DB
database designed to hold student records from assessments aligned with UDL principles

## Development

- Run locally: double-click `run.bat` (debug mode on), or `python app.py`.
- Load demo data into a database: `python -m udl.demo [path-to.sqlite]`.
- Tests: `python -m pip install -r requirements-dev.txt`, then `python -m pytest`.
- Page snapshots live in `tests/snapshots/`. Regenerate them only when a page is meant to change:
  `UPDATE_SNAPSHOTS=1 python -m pytest tests/test_characterisation.py`.
- Code layout: `app.py` starts the app; everything else is in `udl/` (one blueprint per area).

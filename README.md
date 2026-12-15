# UDL_Marks_DB
database designed to hold student records from assessments aligned with UDL principles

## Development

- Run locally: double-click `run.bat` (debug mode on), or `python app.py`.
- Load demo data into a database: `python -m udl.demo [path-to.sqlite]`.
- Tests: `python -m pip install -r requirements-dev.txt`, then `python -m pytest`.
- Page snapshots live in `tests/snapshots/`. Regenerate them only when a page is meant to change:
  `UPDATE_SNAPSHOTS=1 python -m pytest tests/test_characterisation.py`.
- Code layout: `app.py` starts the app; everything else is in `udl/` (one blueprint per area).

## Working with the Rubric Tool Suite

Teachers make and mark assessments offline in the Rubric Tool Suite (`Marking_Tools/Rubric_Tool_Suite`); this database records the results. Files move through shared folders:

| Folder | Who writes it | What it holds |
| --- | --- | --- |
| Rubrics | Whoever runs `Rubric_Generator` (`rubrics.py library`) | One `.json` per rubric set. **Settings > Rubric Sets > Update rubrics** installs them here; teachers press Update rubrics in the Suite. |
| Class lists | This database (**Settings > Class Lists > Download**) | `student_id, first_name, last_name, year_group, subject, class_code`. Teachers import it into the Suite, so names and numbers always match. The same file imports here (**Settings > Class Lists > Import**). |
| Marks inbox | Teachers (Suite: **Export marks for the database**) | One CSV per assessment and class. **Import > Import from the Rubric Tool Suite** previews, then saves; anything already imported is skipped and newer exports replace older marks. |

Marks are stored as outcome → topic → Knowledge/Application, with the level, evidence note and comment. Older marks keep "whole outcome".

Backups: the first use each day and each month copies the database into a `backups` folder beside it (14 daily and 12 monthly kept); **Settings > Backups > Back up now** makes a manual one.

Demo data with made-up students: `python -m udl.demo_school <rubric library folder> <output folder>` writes a class list and marks-inbox files to import.

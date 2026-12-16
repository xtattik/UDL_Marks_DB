"""UDL Marks DB application package."""
import os
import sqlite3
from datetime import date
from pathlib import Path

from flask import Flask, abort, redirect, render_template, request

from . import backup, db
from .location import unsafe_location_reason

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / 'udl_marks_db.sqlite'


def create_app(db_path=None, create_if_missing=False):
    app = Flask(__name__, template_folder=str(ROOT / 'templates'))
    path = str(db_path or os.environ.get('UDL_DB_PATH') or DEFAULT_DB_PATH)
    app.config['DATABASE'] = path
    app.config['DB_BUSY_TIMEOUT_MS'] = db.BUSY_TIMEOUT_MS

    from .admin import bp as admin_bp
    from .analytics import bp as analytics_bp
    from .entry import bp as entry_bp
    from .suite import bp as suite_bp
    app.register_blueprint(analytics_bp)
    app.register_blueprint(suite_bp)
    app.register_blueprint(entry_bp)
    app.register_blueprint(admin_bp)

    problem = unsafe_location_reason(path)
    if problem:
        print('\n*** UDL Marks DB will not open this database ***\n' + problem + '\n')
        app.config['DB_STATE'], app.config['DB_PROBLEM'] = 'unsafe', problem
    elif not os.path.exists(path) and not create_if_missing:
        app.config['DB_STATE'] = 'missing'
    else:
        try:
            db.migrate(path)
            app.config['DB_STATE'] = 'ready'
        except sqlite3.Error as err:
            problem = ('The database could not be opened or upgraded, so nothing has been changed. '
                       'If another teacher is starting UDL Marks DB at the same moment, close this '
                       'window and try again in a minute; otherwise check that this computer can '
                       f'open the shared drive. (Details: {err})')
            print('\n*** UDL Marks DB could not open the database ***\n' + problem + '\n')
            app.config['DB_STATE'], app.config['DB_PROBLEM'] = 'unavailable', problem

    app.teardown_appcontext(db.release_request_connections)

    @app.before_request
    def gate_on_database_state():
        state = app.config['DB_STATE']
        if state in ('unsafe', 'unavailable'):
            title = ('Database location is not safe' if state == 'unsafe'
                     else 'Database could not be opened')
            return render_template('error.html', title=title,
                                   message=app.config['DB_PROBLEM']), 503
        if state == 'missing':
            if request.method == 'POST' and request.path == '/setup/create-database':
                db.create_blank_database(path)
                app.config['DB_STATE'] = 'ready'
                return redirect('/')
            return render_template('create_database.html', db_path=path), 503
        if request.path == '/setup/create-database':
            abort(404)
        _daily_backup()
        return None

    def _daily_backup():
        today = date.today()
        if app.config.get('BACKED_UP_ON') == today:
            return
        try:
            backup.scheduled(path, today)
        except (OSError, sqlite3.Error) as err:  # never block marking because a backup failed
            app.logger.error('Backup failed: %s', err)
            print(f'\n*** UDL Marks DB could not make its daily backup: {err} ***\n')
        app.config['BACKED_UP_ON'] = today

    @app.errorhandler(sqlite3.OperationalError)
    def database_unavailable(err):
        app.logger.error('Database error: %s', err)
        return render_template(
            'error.html', title='Changes not saved',
            message='The database is busy or unreachable, so your changes were not saved. '
                    'Wait a few seconds and try again. If this keeps happening, check that '
                    'this computer can open the shared drive.'), 503

    @app.errorhandler(500)
    def server_error(err):
        return render_template(
            'error.html', title='Something went wrong',
            message='The app hit an unexpected problem and nothing was changed by this request. '
                    'Try again; if it keeps happening, note what you were doing and tell the '
                    'person who looks after UDL Marks DB.'), 500

    return app

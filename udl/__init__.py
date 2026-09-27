"""UDL Marks DB application package."""
import os
import sqlite3
from pathlib import Path

from flask import Flask, render_template

from . import db

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / 'udl_marks_db.sqlite'


def create_app(db_path=None):
    app = Flask(__name__, template_folder=str(ROOT / 'templates'))
    app.config['DATABASE'] = str(db_path or os.environ.get('UDL_DB_PATH') or DEFAULT_DB_PATH)
    app.config['DB_BUSY_TIMEOUT_MS'] = db.BUSY_TIMEOUT_MS

    db.migrate(app.config['DATABASE'])

    from .admin import bp as admin_bp
    from .analytics import bp as analytics_bp
    from .entry import bp as entry_bp
    app.register_blueprint(analytics_bp)
    app.register_blueprint(entry_bp)
    app.register_blueprint(admin_bp)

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

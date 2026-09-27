"""UDL Marks DB application package."""
import os
from pathlib import Path

from flask import Flask

from . import db

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DB_PATH = ROOT / 'udl_marks_db.sqlite'


def create_app(db_path=None):
    app = Flask(__name__, template_folder=str(ROOT / 'templates'))
    app.config['DATABASE'] = str(db_path or os.environ.get('UDL_DB_PATH') or DEFAULT_DB_PATH)
    app.config['DB_BUSY_TIMEOUT_MS'] = db.BUSY_TIMEOUT_MS

    db.init_db(app.config['DATABASE'])

    from .admin import bp as admin_bp
    from .analytics import bp as analytics_bp
    from .entry import bp as entry_bp
    app.register_blueprint(analytics_bp)
    app.register_blueprint(entry_bp)
    app.register_blueprint(admin_bp)
    return app

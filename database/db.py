import json
import sqlite3
from pathlib import Path

from config import BASE_DIR, DB_PATH

SCHEMA_PATH = BASE_DIR / 'database' / 'schema.sql'


def get_db_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def initialize_database():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = get_db_connection()
    with open(SCHEMA_PATH, 'r', encoding='utf-8') as fh:
        script = fh.read()
    conn.executescript(script)
    project_columns = {
        row['name'] for row in conn.execute('PRAGMA table_info(projects)').fetchall()
    }
    if 'project_type' not in project_columns:
        conn.execute(
            "ALTER TABLE projects ADD COLUMN project_type TEXT NOT NULL DEFAULT 'fiber_investment'"
        )
    conn.commit()
    conn.close()


def row_to_dict(row):
    if row is None:
        return None
    return dict(row)

import sqlite3
from contextlib import contextmanager

from .config import DB_PATH


@contextmanager
def connect():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA busy_timeout=15000")
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _add_column_if_missing(db, table: str, column: str, definition: str) -> None:
    existing = {row["name"] for row in db.execute(f"PRAGMA table_info({table})")}
    if column not in existing:
        db.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")


def init_db():
    with connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS workers (
              worker_id TEXT PRIMARY KEY,
              name TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'offline',
              last_seen TEXT NOT NULL,
              metadata_json TEXT NOT NULL DEFAULT '{}'
            );
            CREATE TABLE IF NOT EXISTS projects (
              project_id TEXT PRIMARY KEY,
              name TEXT NOT NULL,
              worker_id TEXT NOT NULL,
              workspace TEXT NOT NULL,
              created_at TEXT NOT NULL,
              FOREIGN KEY(worker_id) REFERENCES workers(worker_id)
            );
            CREATE TABLE IF NOT EXISTS tasks (
              task_id TEXT PRIMARY KEY,
              project_id TEXT NOT NULL,
              task_type TEXT NOT NULL,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL,
              started_at TEXT,
              completed_at TEXT,
              result_json TEXT,
              claimed_by TEXT,
              lease_expires_at TEXT,
              FOREIGN KEY(project_id) REFERENCES projects(project_id)
            );
            """
        )
        # Upgrade databases created by earlier M0 prototypes without discarding data.
        # Add columns before creating indexes that refer to them.
        _add_column_if_missing(db, "workers", "metadata_json", "TEXT NOT NULL DEFAULT '{}'" )
        _add_column_if_missing(db, "tasks", "started_at", "TEXT")
        _add_column_if_missing(db, "tasks", "claimed_by", "TEXT")
        _add_column_if_missing(db, "tasks", "lease_expires_at", "TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_project_status ON tasks(project_id, status, created_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_lease ON tasks(status, lease_expires_at)")

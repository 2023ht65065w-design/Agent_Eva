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
              worker_workspaces_json TEXT NOT NULL DEFAULT '{}',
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
              attempt_count INTEGER NOT NULL DEFAULT 0,
              max_attempts INTEGER NOT NULL DEFAULT 2,
              parent_task_id TEXT,
              assigned_worker_id TEXT,
              assignment_mode TEXT NOT NULL DEFAULT 'manual',
              requirements_json TEXT NOT NULL DEFAULT '{}',
              FOREIGN KEY(project_id) REFERENCES projects(project_id)
            );
            CREATE TABLE IF NOT EXISTS task_events (
              event_id INTEGER PRIMARY KEY AUTOINCREMENT,
              task_id TEXT NOT NULL,
              event_type TEXT NOT NULL,
              actor TEXT NOT NULL,
              details_json TEXT NOT NULL DEFAULT '{}',
              created_at TEXT NOT NULL,
              FOREIGN KEY(task_id) REFERENCES tasks(task_id)
            );
            CREATE TABLE IF NOT EXISTS engineering_change_sets (
              change_set_id TEXT PRIMARY KEY,
              task_id TEXT NOT NULL,
              project_id TEXT NOT NULL,
              worker_id TEXT NOT NULL,
              status TEXT NOT NULL,
              model TEXT NOT NULL,
              files_json TEXT NOT NULL,
              summary TEXT NOT NULL,
              created_at TEXT NOT NULL,
              reviewed_at TEXT,
              applied_at TEXT,
              apply_result_json TEXT,
              claimed_by TEXT,
              lease_expires_at TEXT,
              FOREIGN KEY(task_id) REFERENCES tasks(task_id),
              FOREIGN KEY(project_id) REFERENCES projects(project_id)
            );
            CREATE INDEX IF NOT EXISTS idx_engineering_changes_status ON engineering_change_sets(status, created_at);
            CREATE TABLE IF NOT EXISTS engineering_executions (
              execution_id TEXT PRIMARY KEY,
              change_set_id TEXT NOT NULL,
              task_id TEXT NOT NULL,
              project_id TEXT NOT NULL,
              worker_id TEXT NOT NULL,
              source_path TEXT NOT NULL,
              expected_sha256 TEXT NOT NULL,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL,
              approved_at TEXT,
              claimed_by TEXT,
              lease_expires_at TEXT,
              completed_at TEXT,
              result_json TEXT,
              FOREIGN KEY(change_set_id) REFERENCES engineering_change_sets(change_set_id),
              FOREIGN KEY(task_id) REFERENCES tasks(task_id),
              FOREIGN KEY(project_id) REFERENCES projects(project_id)
            );
            CREATE INDEX IF NOT EXISTS idx_engineering_executions_status
              ON engineering_executions(status, created_at);
            CREATE TABLE IF NOT EXISTS engineering_tests (
              test_id TEXT PRIMARY KEY,
              change_set_id TEXT NOT NULL,
              task_id TEXT NOT NULL,
              project_id TEXT NOT NULL,
              worker_id TEXT NOT NULL,
              test_type TEXT NOT NULL CHECK(test_type IN ('unit','integration')),
              test_source_path TEXT NOT NULL,
              expected_sha256 TEXT NOT NULL,
              status TEXT NOT NULL,
              created_at TEXT NOT NULL,
              approved_at TEXT,
              claimed_by TEXT,
              lease_expires_at TEXT,
              completed_at TEXT,
              result_json TEXT,
              FOREIGN KEY(change_set_id) REFERENCES engineering_change_sets(change_set_id),
              FOREIGN KEY(task_id) REFERENCES tasks(task_id),
              FOREIGN KEY(project_id) REFERENCES projects(project_id)
            );
            CREATE INDEX IF NOT EXISTS idx_engineering_tests_status
              ON engineering_tests(status, created_at);
            CREATE TABLE IF NOT EXISTS ai_execution_lock (
              lock_id INTEGER PRIMARY KEY CHECK(lock_id = 1),
              owner_id TEXT,
              lease_expires_at TEXT,
              fencing_token INTEGER NOT NULL DEFAULT 0
            );
            INSERT OR IGNORE INTO ai_execution_lock(lock_id,owner_id,lease_expires_at,fencing_token)
              VALUES(1,NULL,NULL,0);
            """
        )
        _add_column_if_missing(db, "workers", "metadata_json", "TEXT NOT NULL DEFAULT '{}'" )
        _add_column_if_missing(db, "projects", "worker_workspaces_json", "TEXT NOT NULL DEFAULT '{}'")
        _add_column_if_missing(db, "projects", "status", "TEXT NOT NULL DEFAULT 'active'")
        _add_column_if_missing(db, "projects", "updated_at", "TEXT")
        _add_column_if_missing(db, "projects", "archived_at", "TEXT")
        _add_column_if_missing(db, "tasks", "assigned_worker_id", "TEXT")
        _add_column_if_missing(db, "tasks", "assignment_mode", "TEXT NOT NULL DEFAULT 'manual'")
        _add_column_if_missing(db, "tasks", "requirements_json", "TEXT NOT NULL DEFAULT '{}'")
        # Backfill legacy projects so their original worker/workspace remains schedulable.
        import json
        for project in db.execute(
            "SELECT project_id,worker_id,workspace FROM projects WHERE worker_workspaces_json='{}' OR worker_workspaces_json IS NULL"
        ).fetchall():
            db.execute(
                "UPDATE projects SET worker_workspaces_json=? WHERE project_id=?",
                (json.dumps({project["worker_id"]: project["workspace"]}), project["project_id"]),
            )
        _add_column_if_missing(db, "tasks", "started_at", "TEXT")
        _add_column_if_missing(db, "tasks", "claimed_by", "TEXT")
        _add_column_if_missing(db, "tasks", "lease_expires_at", "TEXT")
        _add_column_if_missing(db, "tasks", "attempt_count", "INTEGER NOT NULL DEFAULT 0")
        _add_column_if_missing(db, "tasks", "max_attempts", "INTEGER NOT NULL DEFAULT 2")
        _add_column_if_missing(db, "tasks", "parent_task_id", "TEXT")
        _add_column_if_missing(db, "tasks", "title", "TEXT")
        _add_column_if_missing(db, "tasks", "description", "TEXT")
        _add_column_if_missing(db, "tasks", "acceptance_criteria_json", "TEXT NOT NULL DEFAULT '[]'")
        _add_column_if_missing(db, "tasks", "approved_by", "TEXT")
        _add_column_if_missing(db, "tasks", "approved_at", "TEXT")
        _add_column_if_missing(db, "tasks", "approval_comment", "TEXT")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_project_status ON tasks(project_id, status, created_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_lease ON tasks(status, lease_expires_at)")
        db.execute("CREATE INDEX IF NOT EXISTS idx_task_events_task ON task_events(task_id, event_id)")

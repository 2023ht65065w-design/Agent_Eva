import importlib
import json
from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient


def setup_client(monkeypatch, tmp_path):
    import agent_eva_server.database as database
    import agent_eva_server.main as main

    monkeypatch.setattr(database, "DB_PATH", tmp_path / "test.db")
    main = importlib.reload(main)
    monkeypatch.setattr(main, "SHARED_TOKEN", "test-secret")
    main.init_db()
    return TestClient(main.app), main, database


def hdr(token="test-secret"):
    return {"Authorization": f"Bearer {token}"}


def register(c, worker_id="hp-local", name="HP Local", metadata=None):
    return c.post(
        "/api/v1/workers/register",
        headers=hdr(),
        json={"worker_id": worker_id, "name": name, "metadata": metadata or {"system": "Linux"}},
    )


def create_project(c, worker_id="hp-local", project_id="demo", workspace="/tmp/agent-eva/demo"):
    return c.post(
        "/api/v1/projects",
        headers=hdr(),
        json={"project_id": project_id, "name": project_id, "worker_id": worker_id, "workspace": workspace},
    )


def test_health_and_landing_page(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    assert c.get("/health").json()["status"] == "ok"
    assert "Agent_Eva" in c.get("/").text
    assert "Agent_Eva Control Center" in c.get("/").text


def test_private_read_endpoints_require_auth(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    assert c.get("/api/v1/workers").status_code == 401
    assert c.get("/api/v1/projects").status_code == 401
    assert c.get("/api/v1/tasks").status_code == 401


def test_worker_registration_metadata_and_auth(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    assert c.post("/api/v1/workers/register", json={"worker_id": "hp", "name": "HP"}).status_code == 401
    response = register(c, metadata={"system": "Linux", "cpu_count": 8})
    assert response.status_code == 200
    workers = c.get("/api/v1/workers", headers=hdr()).json()
    assert workers[0]["worker_id"] == "hp-local"
    assert workers[0]["metadata"]["cpu_count"] == 8


def test_worker_project_ping_lifecycle(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    assert register(c).status_code == 200
    assert create_project(c).status_code == 200
    created = c.post("/api/v1/tasks", headers=hdr(), json={"project_id": "demo", "task_type": "ping"})
    task_id = created.json()["task_id"]
    claimed = c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"]
    assert claimed["task_id"] == task_id
    result = c.post(
        "/api/v1/tasks/result",
        headers=hdr(),
        json={"task_id": task_id, "worker_id": "hp-local", "status": "completed", "result": {"message": "pong"}},
    )
    assert result.status_code == 200
    task = c.get("/api/v1/tasks", headers=hdr()).json()[0]
    assert task["status"] == "completed"
    assert task["result"]["message"] == "pong"


def test_reject_unsupported_task(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    response = c.post("/api/v1/tasks", headers=hdr(), json={"project_id": "demo", "task_type": "shell"})
    assert response.status_code == 400


def test_task_claim_is_exclusive_and_result_is_worker_bound(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, "hp-local")
    register(c, "alienware")
    create_project(c, "hp-local")
    task_id = c.post("/api/v1/tasks", headers=hdr(), json={"project_id": "demo", "task_type": "ping"}).json()["task_id"]
    claimed = c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"]
    assert claimed["task_id"] == task_id
    assert c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"] is None
    wrong_worker = c.post(
        "/api/v1/tasks/result", headers=hdr(),
        json={"task_id": task_id, "worker_id": "alienware", "status": "completed", "result": {}},
    )
    assert wrong_worker.status_code == 404


def test_expired_task_lease_returns_to_queue(monkeypatch, tmp_path):
    c, _, database = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    task_id = c.post("/api/v1/tasks", headers=hdr(), json={"project_id": "demo", "task_type": "ping"}).json()["task_id"]
    c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr())
    expired = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    with database.connect() as db:
        db.execute("UPDATE tasks SET lease_expires_at=? WHERE task_id=?", (expired, task_id))
    claimed_again = c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"]
    assert claimed_again["task_id"] == task_id


def test_migrates_earlier_m0_sqlite_schema(monkeypatch, tmp_path):
    import sqlite3
    import agent_eva_server.database as database

    db_path = tmp_path / "legacy.db"
    monkeypatch.setattr(database, "DB_PATH", db_path)
    conn = sqlite3.connect(db_path)
    conn.executescript(
        """
        CREATE TABLE workers (
          worker_id TEXT PRIMARY KEY, name TEXT NOT NULL,
          status TEXT NOT NULL DEFAULT 'offline', last_seen TEXT NOT NULL
        );
        CREATE TABLE projects (
          project_id TEXT PRIMARY KEY, name TEXT NOT NULL, worker_id TEXT NOT NULL,
          workspace TEXT NOT NULL, created_at TEXT NOT NULL
        );
        CREATE TABLE tasks (
          task_id TEXT PRIMARY KEY, project_id TEXT NOT NULL, task_type TEXT NOT NULL,
          status TEXT NOT NULL, created_at TEXT NOT NULL, completed_at TEXT, result_json TEXT
        );
        """
    )
    conn.close()

    database.init_db()
    with database.connect() as db:
        worker_columns = {row["name"] for row in db.execute("PRAGMA table_info(workers)")}
        task_columns = {row["name"] for row in db.execute("PRAGMA table_info(tasks)")}
    assert "metadata_json" in worker_columns
    assert {"started_at", "claimed_by", "lease_expires_at"}.issubset(task_columns)


def test_dashboard_overview_requires_auth_and_returns_live_summary(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    assert c.get("/api/v1/overview").status_code == 401
    register(c, metadata={"system": "Windows", "cpu_count": 20})
    create_project(c)
    response = c.get("/api/v1/overview", headers=hdr())
    assert response.status_code == 200
    body = response.json()
    assert body["counts"]["workers_total"] == 1
    assert body["counts"]["workers_online"] == 1
    assert body["counts"]["projects_total"] == 1
    assert body["workers"][0]["metadata"]["system"] == "Windows"
    assert body["projects"][0]["project_id"] == "demo"

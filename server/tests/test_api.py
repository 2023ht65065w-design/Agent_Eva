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




def test_dashboard_favicon_is_served_as_svg(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    response = c.get("/favicon.svg")
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("image/svg+xml")
    assert "<svg" in response.text
    assert "Agent_Eva" not in response.text  # Icon is a compact brand mark, not a page.


def test_dashboard_includes_responsive_and_runtime_ui(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    response = c.get("/")
    assert response.status_code == 200
    page = response.text
    assert 'name="viewport"' in page
    assert 'href="/favicon.svg"' in page
    assert "@media(max-width:600px)" in page
    assert "Local AI runtime" in page
    assert "refreshInFlight" in page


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
        INSERT INTO workers(worker_id,name,status,last_seen) VALUES('legacy-worker','Legacy Worker','online','2026-01-01T00:00:00+00:00');
        INSERT INTO projects(project_id,name,worker_id,workspace,created_at) VALUES('legacy-project','Legacy Project','legacy-worker','/tmp/legacy','2026-01-01T00:00:00+00:00');
        INSERT INTO tasks(task_id,project_id,task_type,status,created_at) VALUES('legacy-task','legacy-project','ping','completed','2026-01-01T00:00:00+00:00');
        """
    )
    conn.close()

    database.init_db()
    with database.connect() as db:
        worker_columns = {row["name"] for row in db.execute("PRAGMA table_info(workers)")}
        task_columns = {row["name"] for row in db.execute("PRAGMA table_info(tasks)")}
        worker_count = db.execute("SELECT COUNT(*) FROM workers WHERE worker_id='legacy-worker'").fetchone()[0]
        project_count = db.execute("SELECT COUNT(*) FROM projects WHERE project_id='legacy-project'").fetchone()[0]
        legacy_workspace_map = db.execute("SELECT worker_workspaces_json FROM projects WHERE project_id='legacy-project'").fetchone()[0]
        legacy_project_status = db.execute("SELECT status FROM projects WHERE project_id='legacy-project'").fetchone()[0]
        task_count = db.execute("SELECT COUNT(*) FROM tasks WHERE task_id='legacy-task'").fetchone()[0]
        event_table = db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='task_events'").fetchone()
    assert "metadata_json" in worker_columns
    assert {"started_at", "claimed_by", "lease_expires_at", "attempt_count", "max_attempts", "assigned_worker_id", "assignment_mode", "requirements_json"}.issubset(task_columns)
    assert (worker_count, project_count, task_count) == (1, 1, 1)
    assert json.loads(legacy_workspace_map) == {"legacy-worker": "/tmp/legacy"}
    assert legacy_project_status == "active"
    assert event_table is not None
    assert {"title", "description", "acceptance_criteria_json", "approved_by", "approved_at", "approval_comment"}.issubset(task_columns)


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


def test_task_retry_and_cancel_endpoints(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)

    failed_id = c.post("/api/v1/tasks", headers=hdr(), json={"project_id": "demo", "task_type": "ping"}).json()["task_id"]
    c.get(f"/api/v1/workers/hp-local/tasks/next", headers=hdr())
    failed = c.post("/api/v1/tasks/result", headers=hdr(), json={
        "task_id": failed_id, "worker_id": "hp-local", "status": "failed", "result": {"error": "simulated"}
    })
    assert failed.status_code == 200

    retried = c.post(f"/api/v1/tasks/{failed_id}/retry", headers=hdr())
    assert retried.status_code == 200
    assert retried.json()["parent_task_id"] == failed_id
    retried_task = next(t for t in c.get("/api/v1/tasks", headers=hdr()).json() if t["task_id"] == retried.json()["task_id"])
    assert retried_task["status"] == "queued"

    cancelled = c.post(f"/api/v1/tasks/{retried.json()['task_id']}/cancel", headers=hdr())
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    assert c.post(f"/api/v1/tasks/{retried.json()['task_id']}/cancel", headers=hdr()).status_code == 409


def test_task_lease_retry_limit_fails_task(monkeypatch, tmp_path):
    c, _, database = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    task_id = c.post("/api/v1/tasks", headers=hdr(), json={
        "project_id": "demo", "task_type": "ping", "max_attempts": 1
    }).json()["task_id"]
    claimed = c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"]
    assert claimed["attempt_count"] == 1
    expired = (datetime.now(timezone.utc) - timedelta(seconds=5)).isoformat()
    with database.connect() as db:
        db.execute("UPDATE tasks SET lease_expires_at=? WHERE task_id=?", (expired, task_id))
    response = c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr())
    assert response.json()["task"] is None
    task = next(t for t in c.get("/api/v1/tasks", headers=hdr()).json() if t["task_id"] == task_id)
    assert task["status"] == "failed"
    assert "retry limit" in task["result"]["error"]


def test_task_event_timeline(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    task_id = c.post("/api/v1/tasks", headers=hdr(), json={"project_id": "demo", "task_type": "ping"}).json()["task_id"]
    c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr())
    events = c.get(f"/api/v1/tasks/{task_id}/events", headers=hdr())
    assert events.status_code == 200
    assert [event["event_type"] for event in events.json()] == ["queued", "claimed"]



def test_heartbeat_refreshes_worker_capabilities(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, metadata={"system": "Linux", "memory_available_bytes": 1024})
    response = c.post(
        "/api/v1/workers/hp-local/heartbeat", headers=hdr(),
        json={"metadata": {"system": "Linux", "memory_available_bytes": 4096,
                           "available_tools": {"cmake": True}}},
    )
    assert response.status_code == 200
    worker = c.get("/api/v1/workers", headers=hdr()).json()[0]
    assert worker["metadata"]["memory_available_bytes"] == 4096
    assert worker["metadata"]["available_tools"]["cmake"] is True


def test_automatic_task_claim_uses_capabilities_and_worker_workspace(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, "hp-local", "HP", {"system": "Linux", "memory_available_bytes": 2_000_000_000,
                                    "available_tools": {"cmake": True}, "nvidia_smi_path": None})
    register(c, "alienware", "Alienware", {"system": "Windows", "memory_available_bytes": 8_000_000_000,
                                           "available_tools": {"cmake": True}, "nvidia_smi_path": "nvidia-smi"})
    project = c.post("/api/v1/projects", headers=hdr(), json={
        "project_id": "multi", "name": "Multi worker project", "worker_id": "hp-local",
        "workspace": "/home/dev/projects/multi",
        "worker_workspaces": {"alienware": "C:/AgentEva/multi"},
    })
    assert project.status_code == 200
    task = c.post("/api/v1/tasks", headers=hdr(), json={
        "project_id": "multi", "task_type": "ping", "assignment_mode": "automatic",
        "min_memory_bytes": 4_000_000_000, "required_tools": ["cmake"], "requires_nvidia": True,
    }).json()
    assert task["status"] == "queued"
    # HP is online but does not meet RAM/GPU requirements.
    assert c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"] is None
    claimed = c.get("/api/v1/workers/alienware/tasks/next", headers=hdr()).json()["task"]
    assert claimed["task_id"] == task["task_id"]
    assert claimed["workspace"] == "C:/AgentEva/multi"
    assert claimed["assigned_worker_id"] == "alienware"


def test_manual_task_is_only_claimable_by_selected_project_worker(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, "hp-local", "HP", {"system": "Linux", "memory_bytes": 8_000_000_000})
    register(c, "alienware", "Alienware", {"system": "Windows", "memory_bytes": 8_000_000_000})
    c.post("/api/v1/projects", headers=hdr(), json={
        "project_id": "multi", "name": "Multi", "worker_id": "hp-local",
        "workspace": "/tmp/hp", "worker_workspaces": {"alienware": "C:/work"},
    })
    task = c.post("/api/v1/tasks", headers=hdr(), json={
        "project_id": "multi", "task_type": "ping", "assignment_mode": "manual",
    }).json()
    assert c.get("/api/v1/workers/alienware/tasks/next", headers=hdr()).json()["task"] is None
    claimed = c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"]
    assert claimed["task_id"] == task["task_id"]
    assert claimed["workspace"] == "/tmp/hp"


def test_automatic_task_remains_queued_when_no_worker_meets_requirements(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, metadata={"system": "Linux", "memory_available_bytes": 1024,
                          "available_tools": {"cmake": False}})
    create_project(c)
    task = c.post("/api/v1/tasks", headers=hdr(), json={
        "project_id": "demo", "assignment_mode": "automatic",
        "min_memory_bytes": 100_000, "required_tools": ["cmake"],
    }).json()
    assert c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"] is None
    row = next(t for t in c.get("/api/v1/tasks", headers=hdr()).json() if t["task_id"] == task["task_id"])
    assert row["status"] == "queued"
    assert row["assigned_worker_id"] is None


def test_project_worker_workspace_mapping_is_migrated_and_returned(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, "hp-local", "HP")
    register(c, "alienware", "Alienware")
    response = c.post("/api/v1/projects", headers=hdr(), json={
        "project_id": "mapped", "name": "Mapped", "worker_id": "hp-local",
        "workspace": "/tmp/hp", "worker_workspaces": {"alienware": "C:/mapped"},
    })
    assert response.status_code == 200
    project = c.get("/api/v1/projects", headers=hdr()).json()[0]
    assert project["worker_workspaces"]["hp-local"] == "/tmp/hp"
    assert project["worker_workspaces"]["alienware"] == "C:/mapped"


def test_project_update_archive_restore_and_safe_delete(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, "hp-local", "HP")
    register(c, "alienware", "Alienware")
    assert create_project(c).status_code == 200
    updated = c.patch("/api/v1/projects/demo", headers=hdr(), json={
        "name": "Updated Demo", "worker_id": "alienware", "workspace": "C:/AgentEva/demo"
    })
    assert updated.status_code == 200
    project = c.get("/api/v1/projects/demo", headers=hdr()).json()
    assert project["name"] == "Updated Demo"
    assert project["worker_id"] == "alienware"
    assert project["worker_workspaces"]["hp-local"] == "/tmp/agent-eva/demo"
    assert project["worker_workspaces"]["alienware"] == "C:/AgentEva/demo"

    task = c.post("/api/v1/tasks", headers=hdr(), json={"project_id": "demo", "task_type": "ping"})
    assert task.status_code == 200
    assert c.delete("/api/v1/projects/demo", headers=hdr()).status_code == 409
    assert c.post("/api/v1/projects/demo/archive", headers=hdr()).status_code == 200
    assert c.get("/api/v1/projects/demo", headers=hdr()).json()["status"] == "archived"
    assert c.post("/api/v1/projects/demo/restore", headers=hdr()).status_code == 200
    assert c.get("/api/v1/projects/demo", headers=hdr()).json()["status"] == "active"


def test_project_workspace_mapping_management_and_validation_request(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, "hp-local", "HP")
    register(c, "alienware", "Alienware")
    create_project(c)
    mapped = c.put("/api/v1/projects/demo/workspaces/alienware", headers=hdr(),
                   json={"workspace": "C:/AgentEva/demo"})
    assert mapped.status_code == 200
    project = c.get("/api/v1/projects/demo", headers=hdr()).json()
    assert project["worker_workspaces"]["alienware"] == "C:/AgentEva/demo"
    assert project["workspace_validation"]["alienware"]["status"] == "not_checked"
    assert c.delete("/api/v1/projects/demo/workspaces/hp-local", headers=hdr()).status_code == 409
    assert c.delete("/api/v1/projects/demo/workspaces/alienware", headers=hdr()).status_code == 200
    assert c.post("/api/v1/projects/demo/workspaces/validate", headers=hdr()).json()["status"] == "pending"


def test_archived_project_rejects_new_tasks_and_workspace_changes(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    c.post("/api/v1/projects/demo/archive", headers=hdr())
    assert c.post("/api/v1/tasks", headers=hdr(),
                  json={"project_id": "demo", "task_type": "ping"}).status_code == 409
    assert c.put("/api/v1/projects/demo/workspaces/hp-local", headers=hdr(),
                 json={"workspace": "/tmp/new"}).status_code == 409


def test_project_delete_allowed_only_without_task_history(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    assert c.delete("/api/v1/projects/demo", headers=hdr()).status_code == 200
    assert c.get("/api/v1/projects/demo", headers=hdr()).status_code == 404


def test_worker_heartbeat_receives_workspace_validation_requests(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c, "hp-local", "HP")
    create_project(c)
    first = c.post("/api/v1/workers/hp-local/heartbeat", headers=hdr(),
                   json={"metadata": {"system": "Linux", "workspace_validation": {}}})
    assert first.status_code == 200
    assert first.json()["workspace_checks"] == [
        {"project_id": "demo", "workspace": "/tmp/agent-eva/demo"}
    ]
    c.post("/api/v1/workers/hp-local/heartbeat", headers=hdr(), json={"metadata": {
        "system": "Linux",
        "workspace_validation": {"demo": {"exists": True, "accessible": True, "workspace": "/tmp/agent-eva/demo"}}
    }})
    project = c.get("/api/v1/projects/demo", headers=hdr()).json()
    assert project["workspace_validation"]["hp-local"]["exists"] is True


def test_ai_runtime_status_requires_auth_and_reports_sequential_policy(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    assert c.get("/api/v1/ai/runtime/status").status_code == 401
    import agent_eva_server.ai_runtime as runtime
    monkeypatch.setattr(runtime, "runtime_status", lambda: {
        "provider": "ollama", "available": True, "endpoint": "http://127.0.0.1:11434",
        "configured_model": "qwen2.5-coder:3b", "model_configured": True,
        "models": [{"name": "qwen2.5-coder:3b", "size": 1}], "message": "Local runtime reachable",
    })
    response = c.get("/api/v1/ai/runtime/status", headers=hdr())
    assert response.status_code == 200
    assert response.json()["execution_policy"]["max_active_ai_agents"] == 1
    assert response.json()["execution_policy"]["allow_parallel_ai_agents"] is False


def test_ai_generate_requires_installed_local_model(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    import agent_eva_server.ai_runtime as runtime
    monkeypatch.setattr(runtime, "runtime_status", lambda: {
        "available": True, "models": [{"name": "qwen2.5-coder:3b"}],
    })
    response = c.post("/api/v1/ai/generate", headers=hdr(), json={"prompt": "hello", "model": "missing:latest"})
    assert response.status_code == 400
    assert "not installed" in response.json()["detail"]


def test_ai_generate_uses_one_global_inference_permit(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    import agent_eva_server.ai_runtime as runtime
    monkeypatch.setattr(runtime, "runtime_status", lambda: {
        "available": True, "models": [{"name": "qwen2.5-coder:3b"}],
    })
    monkeypatch.setattr(runtime, "generate", lambda model, prompt, system=None: {
        "response": "local response", "done": True, "total_duration": 123,
    })
    response = c.post("/api/v1/ai/generate", headers=hdr(), json={
        "prompt": "hello", "model": "qwen2.5-coder:3b",
    })
    assert response.status_code == 200
    assert response.json()["response"] == "local response"
    assert response.json()["execution_policy"] == "SEQUENTIAL"
    owner, _ = runtime.acquire_global_inference_lease()
    assert owner is not None
    blocked_owner, _ = runtime.acquire_global_inference_lease()
    assert blocked_owner is None
    runtime.release_global_inference_lease(owner)


def test_ai_generate_returns_service_unavailable_when_runtime_is_down(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    import agent_eva_server.ai_runtime as runtime
    monkeypatch.setattr(runtime, "runtime_status", lambda: {
        "available": False, "message": "Local runtime is unavailable",
    })
    response = c.post("/api/v1/ai/generate", headers=hdr(), json={"prompt": "hello"})
    assert response.status_code == 503


def test_global_inference_lease_recovers_expired_owner(monkeypatch, tmp_path):
    c, _, database = setup_client(monkeypatch, tmp_path)
    import agent_eva_server.ai_runtime as runtime
    with database.connect() as db:
        db.execute(
            "UPDATE ai_execution_lock SET owner_id=?,lease_expires_at=?,fencing_token=? WHERE lock_id=1",
            ("crashed-owner", "2000-01-01T00:00:00+00:00", 7),
        )
    owner, token = runtime.acquire_global_inference_lease()
    assert owner is not None
    assert token == 8
    runtime.release_global_inference_lease(owner)


def test_local_runtime_rejects_public_endpoint(monkeypatch):
    import agent_eva_server.ai_runtime as runtime
    monkeypatch.setenv("AGENT_EVA_OLLAMA_URL", "http://8.8.8.8:11434")
    try:
        runtime.request_json("/api/tags")
    except RuntimeError as exc:
        assert "private" in str(exc).lower()
    else:
        raise AssertionError("Public runtime endpoint must be rejected")


def engineering_payload(**overrides):
    payload = {
        "project_id": "demo",
        "title": "Implement bounded queue",
        "description": "Implement a thread-safe bounded producer-consumer queue in C++17.",
        "requirements": ["Use std::condition_variable", "Protect shared state with a mutex"],
        "acceptance_criteria": ["Unit tests cover close while producer is blocked", "No item is inserted after close"],
    }
    payload.update(overrides)
    return payload


def test_engineering_task_requires_approval_and_is_not_worker_executable(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    created = c.post("/api/v1/engineering-tasks", headers=hdr(), json=engineering_payload())
    assert created.status_code == 200
    body = created.json()
    assert body["status"] == "pending_approval"
    assert body["execution_enabled"] is False

    # Existing worker polling must never claim an engineering proposal.
    assert c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"] is None
    task = next(t for t in c.get("/api/v1/tasks", headers=hdr()).json() if t["task_id"] == body["task_id"])
    assert task["task_type"] == "engineering"
    assert task["status"] == "pending_approval"
    assert task["title"] == "Implement bounded queue"
    assert len(task["acceptance_criteria"]) == 2

    events = c.get(f"/api/v1/tasks/{body['task_id']}/events", headers=hdr()).json()
    assert [event["event_type"] for event in events] == ["submitted_for_approval"]


def test_engineering_task_approval_does_not_queue_execution(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    task_id = c.post("/api/v1/engineering-tasks", headers=hdr(), json=engineering_payload()).json()["task_id"]

    approved = c.post(f"/api/v1/engineering-tasks/{task_id}/approve", headers=hdr(), json={"comment": "Scope reviewed"})
    assert approved.status_code == 200
    assert approved.json()["status"] == "approved"
    assert approved.json()["execution_enabled"] is False
    assert c.get("/api/v1/workers/hp-local/tasks/next", headers=hdr()).json()["task"] is None

    task = next(t for t in c.get("/api/v1/tasks", headers=hdr()).json() if t["task_id"] == task_id)
    assert task["status"] == "approved"
    assert task["approved_by"] == "dashboard"
    assert task["approval_comment"] == "Scope reviewed"
    events = c.get(f"/api/v1/tasks/{task_id}/events", headers=hdr()).json()
    assert [event["event_type"] for event in events] == ["submitted_for_approval", "approved"]
    assert events[-1]["details"]["execution_enabled"] is False
    assert c.post(f"/api/v1/engineering-tasks/{task_id}/approve", headers=hdr(), json={}).status_code == 409


def test_engineering_task_can_be_rejected_once_with_audit_event(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    task_id = c.post("/api/v1/engineering-tasks", headers=hdr(), json=engineering_payload()).json()["task_id"]
    rejected = c.post(f"/api/v1/engineering-tasks/{task_id}/reject", headers=hdr(), json={"comment": "Needs clearer scope"})
    assert rejected.status_code == 200
    assert rejected.json()["status"] == "rejected"
    task = next(t for t in c.get("/api/v1/tasks", headers=hdr()).json() if t["task_id"] == task_id)
    assert task["status"] == "rejected"
    assert task["approval_comment"] == "Needs clearer scope"
    assert [e["event_type"] for e in c.get(f"/api/v1/tasks/{task_id}/events", headers=hdr()).json()] == ["submitted_for_approval", "rejected"]
    assert c.post(f"/api/v1/engineering-tasks/{task_id}/approve", headers=hdr(), json={}).status_code == 409


def test_engineering_task_validates_auth_project_and_content(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    assert c.post("/api/v1/engineering-tasks", json=engineering_payload()).status_code == 401
    register(c)
    create_project(c)
    assert c.post("/api/v1/engineering-tasks", headers=hdr(), json=engineering_payload(project_id="missing")).status_code == 404
    assert c.post("/api/v1/engineering-tasks", headers=hdr(), json=engineering_payload(title="x")).status_code == 422
    assert c.post("/api/v1/engineering-tasks", headers=hdr(), json=engineering_payload(requirements=[" "])).status_code == 422


def test_archived_project_rejects_engineering_task(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    assert c.post("/api/v1/projects/demo/archive", headers=hdr()).status_code == 200
    response = c.post("/api/v1/engineering-tasks", headers=hdr(), json=engineering_payload())
    assert response.status_code == 409


def test_dashboard_exposes_engineering_task_approval_workflow(monkeypatch, tmp_path):
    c, _, _ = setup_client(monkeypatch, tmp_path)
    page = c.get("/").text
    assert "Submit engineering task" in page
    assert "Submit for approval" in page
    assert "pendingApproval" in page
    assert "/api/v1/engineering-tasks" in page
    assert "Click Cancel to abort this decision" in page
    assert "if(comment===null)return;" in page


def test_m43_generation_review_and_worker_apply_flow(monkeypatch, tmp_path):
    c, main, database = setup_client(monkeypatch, tmp_path)
    register(c)
    create_project(c)
    task = c.post('/api/v1/engineering-tasks', headers=hdr(), json={
        'project_id': 'demo', 'title': 'Add queue header',
        'description': 'Generate a reusable bounded queue header.',
        'requirements': ['Use C++17'], 'acceptance_criteria': ['Header contains a queue class']
    }).json()
    task_id = task['task_id']
    assert c.post(f'/api/v1/engineering-tasks/{task_id}/generate', headers=hdr(), json={}).status_code == 409
    assert c.post(f'/api/v1/engineering-tasks/{task_id}/approve', headers=hdr(), json={}).status_code == 200

    monkeypatch.setattr(main.ai_runtime, 'runtime_status', lambda: {
        'available': True, 'models': [{'name': 'qwen3-coder:30b'}]
    })
    monkeypatch.setattr(main.ai_runtime, 'configured_model', lambda: 'qwen3-coder:30b')
    monkeypatch.setattr(main.ai_runtime, 'acquire_global_inference_lease', lambda: ('owner', 7))
    monkeypatch.setattr(main.ai_runtime, 'release_global_inference_lease', lambda owner: None)
    monkeypatch.setattr(main.ai_runtime, 'generate', lambda *args: {
        'response': json.dumps({'summary': 'Add a queue header', 'files': [
            {'path': 'include/bounded_queue.hpp', 'content': '#pragma once\nclass BoundedQueue {};'}
        ]})
    })
    generated = c.post(f'/api/v1/engineering-tasks/{task_id}/generate', headers=hdr(), json={})
    assert generated.status_code == 200, generated.text
    change_id = generated.json()['change_set_id']
    assert generated.json()['status'] == 'pending_review'
    detail = c.get(f'/api/v1/engineering-changes/{change_id}', headers=hdr()).json()
    assert detail['files'][0]['path'] == 'include/bounded_queue.hpp'
    assert c.get(f'/api/v1/workers/hp-local/engineering-changes/next', headers=hdr()).json()['change'] is None

    approved = c.post(f'/api/v1/engineering-changes/{change_id}/approve', headers=hdr(), json={})
    assert approved.status_code == 200
    claimed = c.get('/api/v1/workers/hp-local/engineering-changes/next', headers=hdr()).json()['change']
    assert claimed['change_set_id'] == change_id
    result = c.post('/api/v1/workers/hp-local/engineering-changes/result', headers=hdr(), json={
        'change_set_id': change_id, 'worker_id': 'hp-local', 'status': 'applied',
        'result': {'created_files': ['include/bounded_queue.hpp'], 'commands_executed': False}
    })
    assert result.status_code == 200
    assert result.json()['status'] == 'applied'
    events = c.get(f'/api/v1/tasks/{task_id}/events', headers=hdr()).json()
    assert 'code_proposal_generated' in [e['event_type'] for e in events]
    assert 'code_proposal_approved' in [e['event_type'] for e in events]
    assert 'code_changes_applied' in [e['event_type'] for e in events]


def test_m43_rejects_unsafe_or_oversized_generated_paths(monkeypatch, tmp_path):
    _, main, _ = setup_client(monkeypatch, tmp_path)
    from fastapi import HTTPException
    for path in ('../escape.cpp', '/tmp/escape.cpp', '.git/config', 'C:/outside.cpp'):
        try:
            main._validate_generated_files([{'path': path, 'content': 'x'}])
        except HTTPException as exc:
            assert exc.status_code == 502
        else:
            raise AssertionError(f'Unsafe path accepted: {path}')
    try:
        main._validate_generated_files([{'path': 'large.cpp', 'content': 'x' * (128 * 1024 + 1)}])
    except HTTPException as exc:
        assert exc.status_code == 502
    else:
        raise AssertionError('Oversized file accepted')


def test_m44_execution_requires_applied_change_and_second_approval(monkeypatch, tmp_path):
    c, main, database = setup_client(monkeypatch, tmp_path)
    register(c, "alienware-local", "Alienware")
    create_project(c, "alienware-local", "cpp", "/tmp/agent-eva/cpp")
    task_id = "task-m44"
    change_id = "change-m44"
    with database.connect() as db:
        db.execute("""INSERT INTO tasks(task_id,project_id,task_type,status,created_at,max_attempts)
                      VALUES(?,?,?,?,?,1)""", (task_id, "cpp", "engineering", "approved", main.now()))
        db.execute("""INSERT INTO engineering_change_sets
          (change_set_id,task_id,project_id,worker_id,status,model,files_json,summary,created_at)
          VALUES(?,?,?,?,?,?,?,?,?)""",
          (change_id, task_id, "cpp", "alienware-local", "applied", "local-test",
           json.dumps([{"path":"calculator.cpp","content":"int main(){return 0;}"}]), "test", main.now()))
    created = c.post(f"/api/v1/engineering-changes/{change_id}/executions",
                     headers=hdr(), json={"source_path":"calculator.cpp"})
    assert created.status_code == 200
    execution_id = created.json()["execution_id"]
    assert created.json()["status"] == "pending_approval"
    assert c.get("/api/v1/workers/alienware-local/executions/next", headers=hdr()).json()["execution"] is None
    assert c.post(f"/api/v1/engineering-executions/{execution_id}/approve",
                  headers=hdr(), json={"comment":"approved"}).status_code == 200
    job = c.get("/api/v1/workers/alienware-local/executions/next", headers=hdr()).json()["execution"]
    assert job["execution_id"] == execution_id
    assert job["workspace"] == "/tmp/agent-eva/cpp"
    assert job["expected_sha256"]
    wrong = c.post("/api/v1/workers/other/executions/result", headers=hdr(),
                   json={"execution_id":execution_id,"worker_id":"other","status":"completed","result":{}})
    assert wrong.status_code == 409
    done = c.post("/api/v1/workers/alienware-local/executions/result", headers=hdr(),
                  json={"execution_id":execution_id,"worker_id":"alienware-local",
                        "status":"completed","result":{"message":"ok"}})
    assert done.status_code == 200
    assert c.get("/api/v1/engineering-executions", headers=hdr()).json()[0]["status"] == "completed"


def test_m44_rejects_unsafe_and_non_cpp_sources(monkeypatch, tmp_path):
    c, _, database = setup_client(monkeypatch, tmp_path)
    register(c, "alienware-local", "Alienware")
    create_project(c, "alienware-local", "cpp", "/tmp/agent-eva/cpp")
    with database.connect() as db:
        db.execute("""INSERT INTO tasks(task_id,project_id,task_type,status,created_at,max_attempts)
                      VALUES('task-m44','cpp','engineering','approved',?,1)""", (datetime.now(timezone.utc).isoformat(),))
        db.execute("""INSERT INTO engineering_change_sets
          (change_set_id,task_id,project_id,worker_id,status,model,files_json,summary,created_at)
          VALUES('change-m44','task-m44','cpp','alienware-local','applied','local-test',?,'test',?)""",
          (json.dumps([{"path":"calculator.cpp","content":"int main(){}"},
                       {"path":"notes.txt","content":"hello"}]), datetime.now(timezone.utc).isoformat()))
    assert c.post("/api/v1/engineering-changes/change-m44/executions", headers=hdr(),
                  json={"source_path":"../calculator.cpp"}).status_code == 422
    assert c.post("/api/v1/engineering-changes/change-m44/executions", headers=hdr(),
                  json={"source_path":"notes.txt"}).status_code == 422


def test_m45_test_request_requires_applied_proposal_and_separate_approval(monkeypatch, tmp_path):
    c, main, database = setup_client(monkeypatch, tmp_path)
    register(c, "alienware-local", "Alienware")
    create_project(c, "alienware-local", "cpp", "/tmp/agent-eva/cpp")
    with database.connect() as db:
        db.execute("INSERT INTO tasks(task_id,project_id,task_type,status,created_at,max_attempts) VALUES('task-m45','cpp','engineering','approved',?,1)", (main.now(),))
        db.execute("""INSERT INTO engineering_change_sets(change_set_id,task_id,project_id,worker_id,status,model,files_json,summary,created_at) VALUES('change-m45','task-m45','cpp','alienware-local','applied','local-test',?,'test proposal',?)""", (json.dumps([{"path":"tests/unit.cpp","content":"#include <cassert>\nint main(){assert(2+2==4);}"}]),main.now()))
    created=c.post('/api/v1/engineering-changes/change-m45/tests',headers=hdr(),json={"test_type":"unit","test_source_path":"tests/unit.cpp"})
    assert created.status_code==200,created.text
    test_id=created.json()["test_id"]
    assert created.json()["status"]=="pending_approval"
    assert c.get('/api/v1/workers/alienware-local/tests/next',headers=hdr()).json()["test"] is None
    assert c.post(f'/api/v1/engineering-tests/{test_id}/approve',headers=hdr(),json={}).status_code==200
    job=c.get('/api/v1/workers/alienware-local/tests/next',headers=hdr()).json()["test"]
    assert job["test_id"]==test_id and job["test_type"]=="unit"
    wrong=c.post('/api/v1/workers/other/tests/result',headers=hdr(),json={"test_id":test_id,"worker_id":"other","status":"completed","result":{}})
    assert wrong.status_code==409
    done=c.post('/api/v1/workers/alienware-local/tests/result',headers=hdr(),json={"test_id":test_id,"worker_id":"alienware-local","status":"completed","result":{"message":"Test run passed"}})
    assert done.status_code==200
    assert c.get('/api/v1/engineering-tests',headers=hdr()).json()[0]["status"]=="completed"


def test_m45_rejects_unsafe_or_unapproved_test_sources(monkeypatch, tmp_path):
    c, main, database=setup_client(monkeypatch,tmp_path)
    register(c,"alienware-local","Alienware"); create_project(c,"alienware-local","cpp","/tmp/agent-eva/cpp")
    with database.connect() as db:
        db.execute("INSERT INTO tasks(task_id,project_id,task_type,status,created_at,max_attempts) VALUES('task-m45','cpp','engineering','approved',?,1)",(main.now(),))
        db.execute("INSERT INTO engineering_change_sets(change_set_id,task_id,project_id,worker_id,status,model,files_json,summary,created_at) VALUES('change-m45','task-m45','cpp','alienware-local','applied','local-test',?,'test',?)",(json.dumps([{"path":"tests/test.cpp","content":"int main(){return 0;}"}]),main.now()))
    assert c.post('/api/v1/engineering-changes/change-m45/tests',headers=hdr(),json={"test_type":"unit","test_source_path":"../escape.cpp"}).status_code==422
    assert c.post('/api/v1/engineering-changes/change-m45/tests',headers=hdr(),json={"test_type":"integration","test_source_path":"missing.cpp"}).status_code==422
    assert c.post('/api/v1/engineering-changes/change-m45/tests',headers=hdr(),json={"test_type":"e2e","test_source_path":"tests/test.cpp"}).status_code==422

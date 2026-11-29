import json
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse

from .config import SHARED_TOKEN
from .database import connect, init_db
from .schemas import ProjectCreate, TaskCreate, TaskResult, WorkerHeartbeat, WorkerRegister

APP_VERSION = "0.5.0"
TASK_LEASE_SECONDS = 60
WORKER_ONLINE_SECONDS = 45


@asynccontextmanager
async def lifespan(_app):
    init_db()
    yield


app = FastAPI(title="Agent_Eva Control Plane", version=APP_VERSION, lifespan=lifespan)


def now():
    return datetime.now(timezone.utc).isoformat()


def authenticate(authorization):
    if not SHARED_TOKEN:
        raise HTTPException(503, "Server token is not configured")
    expected = f"Bearer {SHARED_TOKEN}"
    if not authorization or not secrets.compare_digest(authorization, expected):
        raise HTTPException(401, "Invalid worker/server token")


def record_event(db, task_id, event_type, actor, details=None):
    db.execute(
        "INSERT INTO task_events(task_id,event_type,actor,details_json,created_at) VALUES(?,?,?,?,?)",
        (task_id, event_type, actor, json.dumps(details or {}), now()),
    )



def worker_is_eligible(metadata, requirements):
    available_memory_value = metadata.get("memory_available_bytes")
    if available_memory_value is None:
        available_memory_value = metadata.get("memory_bytes", 0)
    available_memory = int(available_memory_value or 0)
    if available_memory < int(requirements.get("min_memory_bytes") or 0):
        return False
    tools = metadata.get("available_tools") or {}
    if any(not tools.get(tool, False) for tool in requirements.get("required_tools", [])):
        return False
    gpu = metadata.get("gpu") or {}
    if requirements.get("requires_nvidia") and not gpu.get("available", bool(metadata.get("nvidia_smi_path"))):
        return False
    return True


def worker_status(last_seen):
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=WORKER_ONLINE_SECONDS)
    try:
        seen = datetime.fromisoformat(last_seen)
        if seen.tzinfo is None:
            seen = seen.replace(tzinfo=timezone.utc)
        return "online" if seen >= cutoff else "offline"
    except (TypeError, ValueError):
        return "unknown"


def serialize_worker(row):
    item = dict(row)
    item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
    item["effective_status"] = worker_status(item["last_seen"])
    return item


def serialize_project(row):
    item = dict(row)
    item["worker_workspaces"] = json.loads(item.pop("worker_workspaces_json", "{}") or "{}")
    return item


def serialize_task(row):
    item = dict(row)
    raw = item.pop("result_json", None)
    item["result"] = json.loads(raw) if raw else None
    item["worker_id"] = item.get("assigned_worker_id") or item.get("worker_id")
    requirements = item.pop("requirements_json", "{}")
    item["requirements"] = json.loads(requirements or "{}")
    return item


@app.get("/health")
def health():
    return {"status": "ok", "service": "agent-eva-server", "version": APP_VERSION}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    from pathlib import Path
    page = Path(__file__).with_name("dashboard.html")
    return page.read_text(encoding="utf-8")


@app.post("/api/v1/workers/register")
def register_worker(body: WorkerRegister, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        db.execute(
            """INSERT INTO workers(worker_id,name,status,last_seen,metadata_json)
               VALUES(?,?,?,?,?)
               ON CONFLICT(worker_id) DO UPDATE SET
                 name=excluded.name,status='online',last_seen=excluded.last_seen,
                 metadata_json=excluded.metadata_json""",
            (body.worker_id, body.name, "online", now(), json.dumps(body.metadata)),
        )
    return {"worker_id": body.worker_id, "status": "registered"}


@app.post("/api/v1/workers/{worker_id}/heartbeat")
def heartbeat(worker_id: str, body: WorkerHeartbeat | None = None, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    metadata_json = json.dumps(body.metadata) if body and body.metadata else None
    with connect() as db:
        if metadata_json is None:
            cur = db.execute("UPDATE workers SET status='online',last_seen=? WHERE worker_id=?", (now(), worker_id))
        else:
            cur = db.execute("UPDATE workers SET status='online',last_seen=?,metadata_json=? WHERE worker_id=?", (now(), metadata_json, worker_id))
        if cur.rowcount == 0:
            raise HTTPException(404, "Worker not registered")
    return {"worker_id": worker_id, "status": "online"}


@app.get("/api/v1/workers")
def workers(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows = db.execute("SELECT * FROM workers ORDER BY name").fetchall()
    return [serialize_worker(row) for row in rows]


@app.post("/api/v1/projects")
def create_project(body: ProjectCreate, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    workspaces = dict(body.worker_workspaces)
    workspaces[body.worker_id] = body.workspace
    if any(not isinstance(path, str) or not path.strip() for path in workspaces.values()):
        raise HTTPException(400, "Every worker workspace must be a non-empty path")
    with connect() as db:
        registered = {row["worker_id"] for row in db.execute("SELECT worker_id FROM workers")}
        missing = sorted(set(workspaces) - registered)
        if missing:
            raise HTTPException(404, f"Workers not registered: {', '.join(missing)}")
        try:
            db.execute(
                """INSERT INTO projects(project_id,name,worker_id,workspace,created_at,worker_workspaces_json)
                   VALUES(?,?,?,?,?,?)""",
                (body.project_id, body.name, body.worker_id, body.workspace, now(), json.dumps(workspaces)),
            )
        except Exception as exc:
            raise HTTPException(409, "Project ID already exists or invalid reference") from exc
    return {"project_id": body.project_id, "status": "registered", "worker_workspaces": workspaces}


@app.get("/api/v1/projects")
def projects(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows = db.execute(
            """SELECT p.*,w.name worker_name FROM projects p
               JOIN workers w USING(worker_id) ORDER BY created_at DESC"""
        ).fetchall()
    return [serialize_project(row) for row in rows]


@app.post("/api/v1/tasks")
def create_task(body: TaskCreate, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    if body.task_type != "ping":
        raise HTTPException(400, "M1.2 supports only harmless ping tasks")
    requirements = {"min_memory_bytes": body.min_memory_bytes,
                    "required_tools": body.required_tools, "requires_nvidia": body.requires_nvidia}
    task_id = str(uuid4())
    with connect() as db:
        project = db.execute("SELECT * FROM projects WHERE project_id=?", (body.project_id,)).fetchone()
        if project is None:
            raise HTTPException(404, "Project not found")
        workspaces = json.loads(project["worker_workspaces_json"] or "{}")
        assigned_worker = None
        if body.assignment_mode == "manual":
            assigned_worker = body.worker_id or project["worker_id"]
            if assigned_worker not in workspaces:
                raise HTTPException(400, "Selected worker has no workspace registered for this project")
        db.execute(
            """INSERT INTO tasks(task_id,project_id,task_type,status,created_at,max_attempts,
               assigned_worker_id,assignment_mode,requirements_json)
               VALUES(?,?,?,?,?,?,?,?,?)""",
            (task_id, body.project_id, "ping", "queued", now(), body.max_attempts,
             assigned_worker, body.assignment_mode, json.dumps(requirements)),
        )
        record_event(db, task_id, "queued", "dashboard", {
            "max_attempts": body.max_attempts, "assignment_mode": body.assignment_mode,
            "assigned_worker_id": assigned_worker, "requirements": requirements})
    return {"task_id": task_id, "status": "queued", "max_attempts": body.max_attempts,
            "assignment_mode": body.assignment_mode, "assigned_worker_id": assigned_worker}


@app.get("/api/v1/workers/{worker_id}/tasks/next")
def next_task(worker_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    current = datetime.now(timezone.utc)
    current_text = current.isoformat()
    lease_expiry = (current + timedelta(seconds=TASK_LEASE_SECONDS)).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        worker = db.execute("SELECT * FROM workers WHERE worker_id=?", (worker_id,)).fetchone()
        if worker is None:
            raise HTTPException(404, "Worker not registered")
        worker_metadata = json.loads(worker["metadata_json"] or "{}")
        if worker_status(worker["last_seen"]) != "online":
            return {"task": None}
        expired = db.execute(
            "SELECT task_id,attempt_count,max_attempts FROM tasks WHERE status='running' AND lease_expires_at IS NOT NULL AND lease_expires_at < ?",
            (current_text,),
        ).fetchall()
        for item in expired:
            if item["attempt_count"] >= item["max_attempts"]:
                db.execute("UPDATE tasks SET status='failed',completed_at=?,lease_expires_at=NULL,result_json=? WHERE task_id=?",
                           (current_text, json.dumps({"error": "Task lease expired; retry limit reached"}), item["task_id"]))
                record_event(db, item["task_id"], "lease_expired_failed", "scheduler", {"attempt_count": item["attempt_count"]})
            else:
                db.execute("UPDATE tasks SET status='queued',claimed_by=NULL,lease_expires_at=NULL WHERE task_id=?", (item["task_id"],))
                record_event(db, item["task_id"], "lease_expired_requeued", "scheduler", {"attempt_count": item["attempt_count"]})
        candidates = db.execute(
            """SELECT t.*,p.workspace,p.worker_id project_worker_id,p.worker_workspaces_json
               FROM tasks t JOIN projects p USING(project_id)
               WHERE t.status='queued' ORDER BY t.created_at LIMIT 100"""
        ).fetchall()
        selected = None
        selected_workspace = None
        for candidate in candidates:
            requirements = json.loads(candidate["requirements_json"] or "{}")
            workspaces = json.loads(candidate["worker_workspaces_json"] or "{}")
            target = candidate["assigned_worker_id"]
            if candidate["assignment_mode"] == "manual":
                target = target or candidate["project_worker_id"]
                if target != worker_id:
                    continue
            elif worker_id not in workspaces:
                continue
            if target and target != worker_id:
                continue
            if not worker_is_eligible(worker_metadata, requirements):
                continue
            selected = candidate
            selected_workspace = workspaces.get(worker_id) or candidate["workspace"]
            break
        if selected is None:
            return {"task": None}
        changed = db.execute(
            """UPDATE tasks SET status='running',started_at=?,claimed_by=?,assigned_worker_id=?,
               lease_expires_at=?,attempt_count=attempt_count+1 WHERE task_id=? AND status='queued'""",
            (current_text, worker_id, worker_id, lease_expiry, selected["task_id"]),
        ).rowcount
        if changed != 1:
            return {"task": None}
        record_event(db, selected["task_id"], "claimed", worker_id, {"lease_expires_at": lease_expiry})
        task = dict(selected)
        task["workspace"] = selected_workspace
        task["attempt_count"] += 1
        task["assigned_worker_id"] = worker_id
        task.pop("worker_workspaces_json", None)
        task.pop("project_worker_id", None)
        task.pop("requirements_json", None)
        return {"task": task, "lease_expires_at": lease_expiry}


@app.post("/api/v1/tasks/result")
def task_result(body: TaskResult, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    if body.status not in {"completed", "failed"}:
        raise HTTPException(400, "Invalid result status")
    with connect() as db:
        cur = db.execute(
            """UPDATE tasks SET status=?,completed_at=?,result_json=?,lease_expires_at=NULL
               WHERE task_id=? AND status='running' AND claimed_by=?""",
            (body.status, now(), json.dumps(body.result), body.task_id, body.worker_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "Running task not found for this worker")
        record_event(db, body.task_id, body.status, body.worker_id, body.result)
    return {"task_id": body.task_id, "status": body.status}


@app.post("/api/v1/tasks/{task_id}/retry")
def retry_task(task_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    new_task_id = str(uuid4())
    with connect() as db:
        old = db.execute("SELECT * FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if old is None:
            raise HTTPException(404, "Task not found")
        if old["status"] not in {"failed", "cancelled"}:
            raise HTTPException(409, "Only failed or cancelled tasks can be retried")
        db.execute(
            """INSERT INTO tasks(task_id,project_id,task_type,status,created_at,max_attempts,parent_task_id,
               assigned_worker_id,assignment_mode,requirements_json)
               VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (new_task_id, old["project_id"], old["task_type"], "queued", now(), old["max_attempts"], task_id,
             old["assigned_worker_id"], old["assignment_mode"], old["requirements_json"]),
        )
        record_event(db, new_task_id, "queued_retry", "dashboard", {"parent_task_id": task_id})
    return {"task_id": new_task_id, "status": "queued", "parent_task_id": task_id}


@app.post("/api/v1/tasks/{task_id}/cancel")
def cancel_task(task_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        cur = db.execute(
            "UPDATE tasks SET status='cancelled',completed_at=?,result_json=? WHERE task_id=? AND status='queued'",
            (now(), json.dumps({"message": "Cancelled before worker claim"}), task_id),
        )
        if cur.rowcount == 0:
            row = db.execute("SELECT status FROM tasks WHERE task_id=?", (task_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Task not found")
            raise HTTPException(409, "Only queued tasks can be cancelled")
        record_event(db, task_id, "cancelled", "dashboard")
    return {"task_id": task_id, "status": "cancelled"}


@app.get("/api/v1/tasks/{task_id}/events")
def task_events(task_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        if not db.execute("SELECT 1 FROM tasks WHERE task_id=?", (task_id,)).fetchone():
            raise HTTPException(404, "Task not found")
        rows = db.execute("SELECT * FROM task_events WHERE task_id=? ORDER BY event_id", (task_id,)).fetchall()
    output = []
    for row in rows:
        item = dict(row)
        item["details"] = json.loads(item.pop("details_json") or "{}")
        output.append(item)
    return output


@app.get("/api/v1/tasks")
def tasks(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows = db.execute(
            """SELECT t.*,p.name project_name,p.worker_id FROM tasks t
               JOIN projects p USING(project_id) ORDER BY t.created_at DESC LIMIT 100"""
        ).fetchall()
    return [serialize_task(row) for row in rows]


@app.get("/api/v1/overview")
def overview(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    cutoff = datetime.now(timezone.utc) - timedelta(seconds=WORKER_ONLINE_SECONDS)
    with connect() as db:
        worker_rows = db.execute("SELECT * FROM workers ORDER BY name").fetchall()
        project_rows = db.execute(
            "SELECT p.*,w.name worker_name FROM projects p JOIN workers w USING(worker_id) ORDER BY p.created_at DESC"
        ).fetchall()
        task_rows = db.execute(
            """SELECT t.*,p.name project_name,p.worker_id FROM tasks t JOIN projects p USING(project_id)
               ORDER BY t.created_at DESC LIMIT 100"""
        ).fetchall()
    workers_out = [serialize_worker(row) for row in worker_rows]
    projects_out = [serialize_project(row) for row in project_rows]
    tasks_out = [serialize_task(row) for row in task_rows]
    statuses = ("queued", "running", "completed", "failed", "cancelled")
    counts = {status: sum(1 for item in tasks_out if item["status"] == status) for status in statuses}
    return {
        "workers": workers_out,
        "projects": projects_out,
        "tasks": tasks_out,
        "counts": {
            "workers_total": len(workers_out),
            "workers_online": sum(1 for item in workers_out if item["effective_status"] == "online"),
            "projects_total": len(project_rows),
            "tasks": counts,
        },
    }

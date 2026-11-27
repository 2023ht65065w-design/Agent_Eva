import json
import secrets
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse

from .config import SHARED_TOKEN
from .database import connect, init_db
from .schemas import ProjectCreate, TaskCreate, TaskResult, WorkerRegister

APP_VERSION = "0.2.0"
TASK_LEASE_SECONDS = 60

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


@app.get("/health")
def health():
    return {"status": "ok", "service": "agent-eva-server", "version": APP_VERSION}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    return """<!doctype html>
<html lang='en'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>
<title>Agent_Eva · M0</title><style>
:root{color-scheme:light dark;font-family:system-ui,-apple-system,Segoe UI,sans-serif}
body{max-width:900px;margin:36px auto;padding:0 20px;line-height:1.55}
header{padding:22px 24px;border:1px solid #8886;border-radius:16px;margin-bottom:18px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(230px,1fr));gap:14px}
.card{border:1px solid #8886;border-radius:14px;padding:18px}
small{opacity:.75}a{margin-right:14px}code{overflow-wrap:anywhere}
</style></head><body>
<header><small>LOCAL-FIRST · DISTRIBUTED ENGINEERING PLATFORM</small><h1>Agent_Eva</h1>
<p>M0 distributed foundation is running. This is the initial status page, not the full dashboard.</p></header>
<div class='grid'>
<section class='card'><h2>HP · Control plane</h2><p>FastAPI, task coordination and SQLite persistence.</p></section>
<section class='card'><h2>HP · Local worker</h2><p>Run as a separate process and register with this server.</p></section>
<section class='card'><h2>Alienware · Worker</h2><p>Connect from Ubuntu or Windows over the trusted private LAN.</p></section>
</div><p><a href='/health'>Health check</a><a href='/docs'>API documentation</a></p>
<p><small>M0 supports authenticated worker registration and harmless ping tasks only. Arbitrary command execution is disabled.</small></p>
</body></html>"""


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
def heartbeat(worker_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        cur = db.execute(
            "UPDATE workers SET status='online',last_seen=? WHERE worker_id=?",
            (now(), worker_id),
        )
        if cur.rowcount == 0:
            raise HTTPException(404, "Worker not registered")
    return {"worker_id": worker_id, "status": "online"}


@app.get("/api/v1/workers")
def workers(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows = db.execute("SELECT * FROM workers ORDER BY name").fetchall()
    output = []
    for row in rows:
        item = dict(row)
        item["metadata"] = json.loads(item.pop("metadata_json") or "{}")
        output.append(item)
    return output


@app.post("/api/v1/projects")
def create_project(body: ProjectCreate, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        if not db.execute("SELECT 1 FROM workers WHERE worker_id=?", (body.worker_id,)).fetchone():
            raise HTTPException(404, "Worker not registered")
        try:
            db.execute(
                "INSERT INTO projects VALUES(?,?,?,?,?)",
                (body.project_id, body.name, body.worker_id, body.workspace, now()),
            )
        except Exception as exc:
            raise HTTPException(409, "Project ID already exists or invalid reference") from exc
    return {"project_id": body.project_id, "status": "registered"}


@app.get("/api/v1/projects")
def projects(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows = db.execute(
            """SELECT p.*,w.name worker_name FROM projects p
               JOIN workers w USING(worker_id) ORDER BY created_at DESC"""
        ).fetchall()
    return [dict(row) for row in rows]


@app.post("/api/v1/tasks")
def create_task(body: TaskCreate, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    if body.task_type != "ping":
        raise HTTPException(400, "M0 supports only harmless ping tasks")
    task_id = str(uuid4())
    with connect() as db:
        if not db.execute("SELECT 1 FROM projects WHERE project_id=?", (body.project_id,)).fetchone():
            raise HTTPException(404, "Project not found")
        db.execute(
            "INSERT INTO tasks(task_id,project_id,task_type,status,created_at) VALUES(?,?,?,?,?)",
            (task_id, body.project_id, "ping", "queued", now()),
        )
    return {"task_id": task_id, "status": "queued"}


@app.get("/api/v1/workers/{worker_id}/tasks/next")
def next_task(worker_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    current = datetime.now(timezone.utc)
    current_text = current.isoformat()
    lease_expiry = (current + timedelta(seconds=TASK_LEASE_SECONDS)).isoformat()
    with connect() as db:
        # Serialize claims so two polls cannot claim the same queued task.
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM workers WHERE worker_id=?", (worker_id,)).fetchone():
            raise HTTPException(404, "Worker not registered")
        db.execute(
            """UPDATE tasks SET status='queued',claimed_by=NULL,lease_expires_at=NULL
               WHERE status='running' AND lease_expires_at IS NOT NULL
                 AND lease_expires_at < ?""",
            (current_text,),
        )
        row = db.execute(
            """SELECT t.task_id,t.project_id,t.task_type,p.workspace
               FROM tasks t JOIN projects p USING(project_id)
               WHERE p.worker_id=? AND t.status='queued'
               ORDER BY t.created_at LIMIT 1""",
            (worker_id,),
        ).fetchone()
        if row is None:
            return {"task": None}
        changed = db.execute(
            """UPDATE tasks SET status='running',started_at=?,claimed_by=?,lease_expires_at=?
               WHERE task_id=? AND status='queued'""",
            (current_text, worker_id, lease_expiry, row["task_id"]),
        ).rowcount
        if changed != 1:
            return {"task": None}
        return {"task": dict(row), "lease_expires_at": lease_expiry}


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
    return {"task_id": body.task_id, "status": body.status}


@app.get("/api/v1/tasks")
def tasks(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows = db.execute("SELECT * FROM tasks ORDER BY created_at DESC LIMIT 100").fetchall()
    output = []
    for row in rows:
        item = dict(row)
        item["result"] = json.loads(item.pop("result_json")) if item["result_json"] else None
        output.append(item)
    return output

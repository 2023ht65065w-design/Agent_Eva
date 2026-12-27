import json
import secrets
import hashlib
import re
from pathlib import Path
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse

from .config import SHARED_TOKEN
from .database import connect, init_db
from .schemas import AIGenerateRequest, EngineeringTaskCreate, EngineeringChangeGenerate, EngineeringChangeDecision, EngineeringChangeResult, EngineeringExecutionCreate, EngineeringExecutionDecision, EngineeringExecutionResult, EngineeringTestCreate, EngineeringTestDecision, EngineeringTestResult, TaskApprovalDecision, ProjectCreate, ProjectUpdate, WorkspaceMapping, TaskCreate, TaskResult, WorkerHeartbeat, WorkerRegister
from . import ai_runtime

APP_VERSION = "0.10.0"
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
    item.pop("primary_worker_metadata_json", None)
    item.pop("validation_worker_id", None)
    item["workspace_validation"] = {}
    with connect() as db:
        for worker_id in item["worker_workspaces"]:
            worker = db.execute("SELECT metadata_json FROM workers WHERE worker_id=?", (worker_id,)).fetchone()
            metadata = json.loads(worker["metadata_json"] or "{}") if worker else {}
            result = (metadata.get("workspace_validation") or {}).get(item["project_id"])
            item["workspace_validation"][worker_id] = result or {"status": "not_checked"}
    return item


def serialize_task(row):
    item = dict(row)
    raw = item.pop("result_json", None)
    item["result"] = json.loads(raw) if raw else None
    item["worker_id"] = (item.get("assigned_worker_id") if item.get("task_type") == "engineering"
                         else item.get("assigned_worker_id") or item.get("worker_id"))
    requirements = item.pop("requirements_json", "{}")
    item["requirements"] = json.loads(requirements or "{}")
    item["acceptance_criteria"] = json.loads(item.pop("acceptance_criteria_json", "[]") or "[]")
    return item


@app.get("/health")
def health():
    return {"status": "ok", "service": "agent-eva-server", "version": APP_VERSION}


@app.get("/", response_class=HTMLResponse)
def dashboard():
    from pathlib import Path
    page = Path(__file__).with_name("dashboard.html")
    return page.read_text(encoding="utf-8")


@app.get("/favicon.svg", include_in_schema=False)
def favicon():
    from fastapi.responses import Response
    from pathlib import Path
    icon = Path(__file__).with_name("favicon.svg")
    return Response(icon.read_text(encoding="utf-8"), media_type="image/svg+xml")


@app.get("/api/v1/ai/runtime/status")
def ai_runtime_status(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    status = ai_runtime.runtime_status()
    status["execution_policy"] = {
        "mode": "SEQUENTIAL",
        "max_active_ai_agents": 1,
        "allow_parallel_ai_agents": False,
        "scope": "GLOBAL_AGENT_EVA_PLATFORM",
    }
    return status


@app.post("/api/v1/ai/generate")
def ai_generate(body: AIGenerateRequest, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    status = ai_runtime.runtime_status()
    if not status["available"]:
        raise HTTPException(503, status["message"])
    model = (body.model or ai_runtime.configured_model()).strip()
    if not model:
        raise HTTPException(400, "No model selected. Set AGENT_EVA_MODEL or provide a model name.")
    available_models = {item["name"] for item in status["models"]}
    if model not in available_models:
        raise HTTPException(400, f"Model '{model}' is not installed in the configured local runtime.")
    owner, fencing_token = ai_runtime.acquire_global_inference_lease()
    if owner is None:
        raise HTTPException(409, "Another Agent_Eva inference is active. Global sequential execution is enforced.")
    try:
        try:
            result = ai_runtime.generate(model, body.prompt, body.system)
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
        return {
            "provider": "ollama",
            "model": model,
            "response": result.get("response", ""),
            "done": bool(result.get("done", False)),
            "total_duration_ns": result.get("total_duration"),
            "fencing_token": fencing_token,
            "execution_policy": "SEQUENTIAL",
        }
    finally:
        ai_runtime.release_global_inference_lease(owner)


MAX_CHANGE_FILES = 8
MAX_FILE_BYTES = 128 * 1024
MAX_CHANGESET_BYTES = 512 * 1024


def _validate_generated_files(raw_files):
    if not isinstance(raw_files, list) or not raw_files or len(raw_files) > MAX_CHANGE_FILES:
        raise HTTPException(502, f"Model must return between 1 and {MAX_CHANGE_FILES} files")
    cleaned, total = [], 0
    for item in raw_files:
        if not isinstance(item, dict) or not isinstance(item.get("path"), str) or not isinstance(item.get("content"), str):
            raise HTTPException(502, "Each generated file must contain string path and content fields")
        rel = item["path"].replace("\\", "/").strip()
        parts = rel.split("/")
        blocked_names = {".env", ".env.local", "id_rsa", "id_ed25519", "credentials.json", "secrets.json"}
        blocked_parts = {".git", ".venv", "__pycache__", "node_modules"}
        suffix = Path(rel).suffix.lower()
        allowed_suffixes = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".py",
                            ".txt", ".md", ".json", ".yaml", ".yml", ".toml", ".cmake", ".xml",
                            ".qml", ".ui", ".js", ".ts", ".css", ".html", ".rs", ".go", ".java",
                            ".kt", ".cs", ".sql", ".ini", ".cfg"}
        if (not rel or rel.startswith("/") or re.match(r"^[A-Za-z]:", rel)
                or any(part in ("", ".", "..") for part in parts)
                or any(part.lower() in blocked_parts for part in parts)
                or any(part.lower() in blocked_names or part.lower().startswith(".env.") for part in parts)
                or (suffix not in allowed_suffixes and parts[-1] not in {"Makefile", "CMakeLists.txt"})):
            raise HTTPException(502, f"Unsafe generated file path: {rel!r}")
        content = item["content"]
        size = len(content.encode("utf-8"))
        if size == 0 or size > MAX_FILE_BYTES:
            raise HTTPException(502, f"Generated file {rel} is empty or exceeds {MAX_FILE_BYTES} bytes")
        total += size
        if total > MAX_CHANGESET_BYTES:
            raise HTTPException(502, "Generated changes exceed the total size limit")
        if any(existing["path"] == rel for existing in cleaned):
            raise HTTPException(502, f"Duplicate generated path: {rel}")
        cleaned.append({"path": rel, "content": content, "sha256": hashlib.sha256(content.encode("utf-8")).hexdigest()})
    return cleaned


@app.post("/api/v1/engineering-tasks/{task_id}/generate")
def generate_engineering_changes(task_id: str, body: EngineeringChangeGenerate,
                                 authorization: str | None = Header(default=None)):
    """Generate a bounded source-file proposal; this never writes to a project workspace."""
    authenticate(authorization)
    with connect() as db:
        row = db.execute("""SELECT t.*,p.name project_name,p.worker_id project_worker_id,
                         p.worker_workspaces_json,p.workspace FROM tasks t JOIN projects p USING(project_id)
                         WHERE t.task_id=?""", (task_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Engineering task not found")
        if row["task_type"] != "engineering" or row["status"] != "approved":
            raise HTTPException(409, "Only approved engineering proposals can generate code")
        worker_id = row["assigned_worker_id"] or row["project_worker_id"]
        mapping = json.loads(row["worker_workspaces_json"] or "{}")
        if worker_id not in mapping:
            raise HTTPException(409, "Project has no workspace mapping for its selected worker")
        worker = db.execute("SELECT metadata_json FROM workers WHERE worker_id=?", (worker_id,)).fetchone()
        if worker is None:
            raise HTTPException(409, "Selected project worker is not registered")
        task = dict(row)
    status = ai_runtime.runtime_status()
    if not status["available"]:
        raise HTTPException(503, status["message"])
    model = (body.model or ai_runtime.configured_model()).strip()
    if not model:
        raise HTTPException(400, "No local model selected")
    if model not in {item["name"] for item in status["models"]}:
        raise HTTPException(400, f"Model '{model}' is not installed in the local runtime")
    requirements = json.loads(task["requirements_json"] or "{}")
    criteria = json.loads(task["acceptance_criteria_json"] or "[]")
    prompt = ("Return ONLY valid JSON with this exact shape: {\\\"summary\\\":string,\\\"files\\\":[{\\\"path\\\":relative_path,\\\"content\\\":complete_file_contents}]}. "
              "Generate new files only; do not propose modifications to existing files. No markdown fences. "
              "Paths must be relative to the project workspace. Do not include shell commands, scripts intended for execution, "
              "secrets, binaries, symlinks, or paths containing .. . Limit to 8 files and 128 KiB per file.\n"
              f"Project: {task['project_name']} ({task['project_id']})\nTitle: {task['title']}\n"
              f"Description: {task['description']}\nRequirements: {json.dumps(requirements.get('items', []))}\n"
              f"Acceptance criteria: {json.dumps(criteria)}\n"
              "Produce maintainable source code and include comments only where useful.")
    owner, fencing_token = ai_runtime.acquire_global_inference_lease()
    if owner is None:
        raise HTTPException(409, "Another Agent_Eva inference is active. Global sequential execution is enforced.")
    try:
        try:
            generated = ai_runtime.generate(model, prompt, "You are Agent_Eva's code proposal generator. Return strict JSON only.")
        except RuntimeError as exc:
            raise HTTPException(502, str(exc)) from exc
    finally:
        ai_runtime.release_global_inference_lease(owner)
    try:
        payload = json.loads(generated.get("response", ""))
    except (TypeError, json.JSONDecodeError) as exc:
        raise HTTPException(502, "Local model did not return valid JSON. No files were written.") from exc
    files = _validate_generated_files(payload.get("files") if isinstance(payload, dict) else None)
    summary = str(payload.get("summary", "Generated source proposal"))[:2000]
    change_set_id = str(uuid4())
    with connect() as db:
        db.execute("""INSERT INTO engineering_change_sets
            (change_set_id,task_id,project_id,worker_id,status,model,files_json,summary,created_at)
            VALUES(?,?,?,?,?,?,?,?,?)""",
            (change_set_id, task_id, task["project_id"], worker_id, "pending_review", model,
             json.dumps(files), summary, now()))
        record_event(db, task_id, "code_proposal_generated", "ollama", {
            "change_set_id": change_set_id, "file_count": len(files), "model": model,
            "fencing_token": fencing_token, "workspace_write": False})
    return {"change_set_id": change_set_id, "task_id": task_id, "status": "pending_review",
            "summary": summary, "files": [{"path": f["path"], "bytes": len(f["content"].encode()), "sha256": f["sha256"]} for f in files],
            "workspace_write": False}


@app.get("/api/v1/engineering-changes")
def list_engineering_changes(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows = db.execute("""SELECT c.*,t.title,p.name project_name FROM engineering_change_sets c
                           JOIN tasks t USING(task_id) JOIN projects p USING(project_id)
                           ORDER BY c.created_at DESC LIMIT 50""").fetchall()
    return [{"change_set_id": r["change_set_id"], "task_id": r["task_id"], "title": r["title"],
             "project_name": r["project_name"], "worker_id": r["worker_id"], "status": r["status"],
             "model": r["model"], "summary": r["summary"], "created_at": r["created_at"],
             "files": [{"path": f["path"], "bytes": len(f["content"].encode()), "sha256": f["sha256"]}
                       for f in json.loads(r["files_json"]) ]} for r in rows]


@app.get("/api/v1/engineering-changes/{change_set_id}")
def get_engineering_change(change_set_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT * FROM engineering_change_sets WHERE change_set_id=?", (change_set_id,)).fetchone()
    if row is None:
        raise HTTPException(404, "Change proposal not found")
    item = dict(row)
    item["files"] = json.loads(item.pop("files_json"))
    item["apply_result"] = json.loads(item.pop("apply_result_json") or "null")
    return item


@app.post("/api/v1/engineering-changes/{change_set_id}/approve")
def approve_engineering_change(change_set_id: str, body: EngineeringChangeDecision,
                               authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT task_id,status FROM engineering_change_sets WHERE change_set_id=?", (change_set_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Change proposal not found")
        if row["status"] != "pending_review":
            raise HTTPException(409, "Only proposals pending review can be approved")
        db.execute("UPDATE engineering_change_sets SET status='approved_for_apply',reviewed_at=? WHERE change_set_id=?",
                   (now(), change_set_id))
        record_event(db, row["task_id"], "code_proposal_approved", "dashboard", {
            "change_set_id": change_set_id, "comment": body.comment,
            "apply_policy": "create_new_files_only"})
    return {"change_set_id": change_set_id, "status": "approved_for_apply",
            "message": "Approved for bounded creation of new files on the assigned worker; no commands/builds/tests are run."}


@app.post("/api/v1/engineering-changes/{change_set_id}/reject")
def reject_engineering_change(change_set_id: str, body: EngineeringChangeDecision,
                              authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT task_id,status FROM engineering_change_sets WHERE change_set_id=?", (change_set_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Change proposal not found")
        if row["status"] != "pending_review":
            raise HTTPException(409, "Only proposals pending review can be rejected")
        db.execute("UPDATE engineering_change_sets SET status='rejected',reviewed_at=? WHERE change_set_id=?", (now(), change_set_id))
        record_event(db, row["task_id"], "code_proposal_rejected", "dashboard", {
            "change_set_id": change_set_id, "comment": body.comment})
    return {"change_set_id": change_set_id, "status": "rejected"}


@app.get("/api/v1/workers/{worker_id}/engineering-changes/next")
def next_engineering_change(worker_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    expiry = (datetime.now(timezone.utc) + timedelta(seconds=120)).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        worker = db.execute("SELECT 1 FROM workers WHERE worker_id=?", (worker_id,)).fetchone()
        if worker is None:
            raise HTTPException(404, "Worker not registered")
        expired = db.execute("""UPDATE engineering_change_sets SET status='approved_for_apply',claimed_by=NULL,lease_expires_at=NULL
                                WHERE status='applying' AND lease_expires_at IS NOT NULL AND lease_expires_at < ?""", (now(),)).rowcount
        if expired:
            rows = db.execute("SELECT task_id,change_set_id FROM engineering_change_sets WHERE status='approved_for_apply' AND claimed_by IS NULL").fetchall()
            for item in rows:
                record_event(db, item["task_id"], "code_proposal_apply_lease_recovered", "scheduler", {"change_set_id": item["change_set_id"]})
        row = db.execute("""SELECT * FROM engineering_change_sets WHERE worker_id=? AND status='approved_for_apply'
                           ORDER BY created_at LIMIT 1""", (worker_id,)).fetchone()
        if row is None:
            return {"change": None}
        changed = db.execute("""UPDATE engineering_change_sets SET status='applying',claimed_by=?,lease_expires_at=?
                               WHERE change_set_id=? AND status='approved_for_apply'""",
                             (worker_id, expiry, row["change_set_id"])).rowcount
        if changed != 1:
            return {"change": None}
        record_event(db, row["task_id"], "code_proposal_claimed", worker_id, {"change_set_id": row["change_set_id"]})
        return {"change": {"change_set_id": row["change_set_id"], "project_id": row["project_id"],
                "workspace": json.loads(db.execute("SELECT worker_workspaces_json FROM projects WHERE project_id=?", (row["project_id"],)).fetchone()[0] or "{}").get(worker_id),
                "files": json.loads(row["files_json"])}}


@app.post("/api/v1/workers/{worker_id}/engineering-changes/result")
def engineering_change_result(worker_id: str, body: EngineeringChangeResult,
                              authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT task_id,status,claimed_by FROM engineering_change_sets WHERE change_set_id=?", (body.change_set_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Change proposal not found")
        if body.worker_id != worker_id:
            raise HTTPException(403, "Worker identity does not match the result endpoint")
        if row["status"] != "applying" or row["claimed_by"] != worker_id:
            raise HTTPException(409, "Change proposal is not leased to this worker")
        final_status = "applied" if body.status == "applied" else "apply_failed"
        db.execute("UPDATE engineering_change_sets SET status=?,applied_at=?,apply_result_json=?,lease_expires_at=NULL WHERE change_set_id=?",
                   (final_status, now(), json.dumps(body.result), body.change_set_id))
        record_event(db, row["task_id"], "code_changes_" + body.status, worker_id,
                     {"change_set_id": body.change_set_id, "result": body.result})
    return {"change_set_id": body.change_set_id, "status": final_status}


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
        checks = db.execute(
            """SELECT project_id, worker_workspaces_json FROM projects
               WHERE status='active' ORDER BY name"""
        ).fetchall()
        workspace_checks = []
        for project in checks:
            mapping = json.loads(project["worker_workspaces_json"] or "{}")
            if worker_id in mapping:
                workspace_checks.append({"project_id": project["project_id"], "workspace": mapping[worker_id]})
    return {"worker_id": worker_id, "status": "online", "workspace_checks": workspace_checks}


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
            """SELECT p.*,w.name worker_name,w.metadata_json primary_worker_metadata_json,
                      w.worker_id validation_worker_id
               FROM projects p JOIN workers w USING(worker_id)
               ORDER BY p.created_at DESC"""
        ).fetchall()
    return [serialize_project(row) for row in rows]


@app.get("/api/v1/projects/{project_id}")
def project_detail(project_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute(
            """SELECT p.*,w.name worker_name,w.metadata_json primary_worker_metadata_json,
                      w.worker_id validation_worker_id
               FROM projects p JOIN workers w USING(worker_id) WHERE p.project_id=?""",
            (project_id,),
        ).fetchone()
    if row is None:
        raise HTTPException(404, "Project not found")
    return serialize_project(row)


@app.patch("/api/v1/projects/{project_id}")
def update_project(project_id: str, body: ProjectUpdate, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    changes = body.model_dump(exclude_unset=True)
    if not changes:
        raise HTTPException(400, "No project fields supplied")
    with connect() as db:
        project = db.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if project is None:
            raise HTTPException(404, "Project not found")
        if project["status"] != "active":
            raise HTTPException(409, "Archived projects must be restored before editing")
        name = changes.get("name", project["name"])
        worker_id = changes.get("worker_id", project["worker_id"])
        if worker_id != project["worker_id"] and "workspace" not in changes:
            raise HTTPException(400, "Provide the new worker's workspace when changing the primary worker")
        workspace = changes.get("workspace", project["workspace"])
        mapping = json.loads(project["worker_workspaces_json"] or "{}")
        if worker_id not in {r["worker_id"] for r in db.execute("SELECT worker_id FROM workers")}:
            raise HTTPException(404, "Selected worker is not registered")
        if worker_id != project["worker_id"]:
            mapping.setdefault(project["worker_id"], project["workspace"])
        mapping[worker_id] = workspace
        db.execute(
            """UPDATE projects SET name=?,worker_id=?,workspace=?,worker_workspaces_json=?,
                      updated_at=? WHERE project_id=?""",
            (name, worker_id, workspace, json.dumps(mapping), now(), project_id),
        )
    return {"project_id": project_id, "status": "updated"}


@app.post("/api/v1/projects/{project_id}/archive")
def archive_project(project_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        cur = db.execute(
            "UPDATE projects SET status='archived',archived_at=?,updated_at=? WHERE project_id=? AND status='active'",
            (now(), now(), project_id),
        )
        if cur.rowcount == 0:
            row = db.execute("SELECT status FROM projects WHERE project_id=?", (project_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Project not found")
            raise HTTPException(409, "Project is already archived")
    return {"project_id": project_id, "status": "archived"}


@app.post("/api/v1/projects/{project_id}/restore")
def restore_project(project_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        cur = db.execute(
            "UPDATE projects SET status='active',archived_at=NULL,updated_at=? WHERE project_id=? AND status='archived'",
            (now(), project_id),
        )
        if cur.rowcount == 0:
            row = db.execute("SELECT status FROM projects WHERE project_id=?", (project_id,)).fetchone()
            if row is None:
                raise HTTPException(404, "Project not found")
            raise HTTPException(409, "Project is already active")
    return {"project_id": project_id, "status": "active"}


@app.delete("/api/v1/projects/{project_id}")
def delete_project(project_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT project_id FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Project not found")
        task_count = db.execute("SELECT COUNT(*) FROM tasks WHERE project_id=?", (project_id,)).fetchone()[0]
        if task_count:
            raise HTTPException(409, "Project has task history; archive it instead of deleting")
        db.execute("DELETE FROM projects WHERE project_id=?", (project_id,))
    return {"project_id": project_id, "status": "deleted"}


@app.put("/api/v1/projects/{project_id}/workspaces/{worker_id}")
def set_project_workspace(project_id: str, worker_id: str, body: WorkspaceMapping,
                          authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        project = db.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if project is None:
            raise HTTPException(404, "Project not found")
        if project["status"] != "active":
            raise HTTPException(409, "Restore the project before changing workspaces")
        if not db.execute("SELECT 1 FROM workers WHERE worker_id=?", (worker_id,)).fetchone():
            raise HTTPException(404, "Worker not registered")
        mapping = json.loads(project["worker_workspaces_json"] or "{}")
        mapping[worker_id] = body.workspace.strip()
        db.execute("UPDATE projects SET worker_workspaces_json=?,updated_at=? WHERE project_id=?",
                   (json.dumps(mapping), now(), project_id))
    return {"project_id": project_id, "worker_id": worker_id, "workspace": body.workspace.strip(), "status": "mapped"}


@app.delete("/api/v1/projects/{project_id}/workspaces/{worker_id}")
def remove_project_workspace(project_id: str, worker_id: str,
                             authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        project = db.execute("SELECT * FROM projects WHERE project_id=?", (project_id,)).fetchone()
        if project is None:
            raise HTTPException(404, "Project not found")
        if worker_id == project["worker_id"]:
            raise HTTPException(409, "The primary worker mapping cannot be removed; change the primary worker first")
        mapping = json.loads(project["worker_workspaces_json"] or "{}")
        if worker_id not in mapping:
            raise HTTPException(404, "Workspace mapping not found")
        del mapping[worker_id]
        db.execute("UPDATE projects SET worker_workspaces_json=?,updated_at=? WHERE project_id=?",
                   (json.dumps(mapping), now(), project_id))
    return {"project_id": project_id, "worker_id": worker_id, "status": "mapping_removed"}


@app.post("/api/v1/projects/{project_id}/workspaces/validate")
def request_workspace_validation(project_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        if not db.execute("SELECT 1 FROM projects WHERE project_id=?", (project_id,)).fetchone():
            raise HTTPException(404, "Project not found")
    return {"project_id": project_id, "status": "pending",
            "message": "Workers will validate their mapped paths on their next heartbeat."}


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
        if project["status"] != "active":
            raise HTTPException(409, "Archived projects cannot receive new tasks")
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


@app.post("/api/v1/engineering-tasks")
def create_engineering_task(body: EngineeringTaskCreate, authorization: str | None = Header(default=None)):
    """Create an approval-gated engineering task; this endpoint never queues worker execution."""
    authenticate(authorization)
    task_id = str(uuid4())
    title = body.title.strip()
    description = body.description.strip()
    requirements = [item.strip() for item in body.requirements if item.strip()]
    criteria = [item.strip() for item in body.acceptance_criteria if item.strip()]
    if len(title) < 3 or len(description) < 10:
        raise HTTPException(422, "Title must contain at least 3 characters and description at least 10")
    if not requirements or not criteria:
        raise HTTPException(422, "At least one non-empty requirement and acceptance criterion is required")
    with connect() as db:
        project = db.execute("SELECT status FROM projects WHERE project_id=?", (body.project_id,)).fetchone()
        if project is None:
            raise HTTPException(404, "Project not found")
        if project["status"] != "active":
            raise HTTPException(409, "Archived projects cannot receive new engineering tasks")
        db.execute(
            """INSERT INTO tasks(task_id,project_id,task_type,status,created_at,max_attempts,
               assignment_mode,requirements_json,title,description,acceptance_criteria_json)
               VALUES(?,?,?,?,?,?,?,?,?,?,?)""",
            (task_id, body.project_id, "engineering", "pending_approval", now(), 1,
             "manual", json.dumps({"items": requirements}), title, description, json.dumps(criteria)),
        )
        record_event(db, task_id, "submitted_for_approval", "dashboard", {
            "title": body.title.strip(), "requirements_count": len(requirements),
            "acceptance_criteria_count": len(criteria)})
    return {"task_id": task_id, "task_type": "engineering", "status": "pending_approval",
            "execution_enabled": False}


@app.post("/api/v1/engineering-tasks/{task_id}/approve")
def approve_engineering_task(task_id: str, body: TaskApprovalDecision,
                             authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT task_type,status FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Task not found")
        if row["task_type"] != "engineering":
            raise HTTPException(409, "Only engineering tasks use this approval workflow")
        if row["status"] != "pending_approval":
            raise HTTPException(409, "Only tasks pending approval can be approved")
        approved_at = now()
        db.execute("UPDATE tasks SET status='approved',approved_by='dashboard',approved_at=?,approval_comment=? WHERE task_id=?",
                   (approved_at, body.comment, task_id))
        record_event(db, task_id, "approved", "dashboard", {"comment": body.comment,
                      "execution_enabled": False})
    return {"task_id": task_id, "status": "approved", "execution_enabled": False,
            "message": "Approved for a future controlled execution milestone; not dispatched to workers."}


@app.post("/api/v1/engineering-tasks/{task_id}/reject")
def reject_engineering_task(task_id: str, body: TaskApprovalDecision,
                            authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT task_type,status FROM tasks WHERE task_id=?", (task_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Task not found")
        if row["task_type"] != "engineering":
            raise HTTPException(409, "Only engineering tasks use this approval workflow")
        if row["status"] != "pending_approval":
            raise HTTPException(409, "Only tasks pending approval can be rejected")
        db.execute("UPDATE tasks SET status='rejected',completed_at=?,approval_comment=? WHERE task_id=?",
                   (now(), body.comment, task_id))
        record_event(db, task_id, "rejected", "dashboard", {"comment": body.comment})
    return {"task_id": task_id, "status": "rejected"}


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
        project_state = db.execute("SELECT status FROM projects WHERE project_id=?", (old["project_id"],)).fetchone()
        if project_state and project_state["status"] != "active":
            raise HTTPException(409, "Restore the project before retrying its tasks")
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
            """SELECT p.*,w.name worker_name,w.metadata_json primary_worker_metadata_json,
                      w.worker_id validation_worker_id
               FROM projects p JOIN workers w USING(worker_id) ORDER BY p.created_at DESC"""
        ).fetchall()
        task_rows = db.execute(
            """SELECT t.*,p.name project_name,p.worker_id FROM tasks t JOIN projects p USING(project_id)
               ORDER BY t.created_at DESC LIMIT 100"""
        ).fetchall()
    workers_out = [serialize_worker(row) for row in worker_rows]
    projects_out = [serialize_project(row) for row in project_rows]
    tasks_out = [serialize_task(row) for row in task_rows]
    statuses = ("queued", "running", "completed", "failed", "cancelled", "pending_approval", "approved", "rejected")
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


# M4.4 — separately approved, fixed-policy C++ build and execution.
@app.post("/api/v1/engineering-changes/{change_set_id}/executions")
def create_engineering_execution(change_set_id: str, body: EngineeringExecutionCreate,
                                 authorization: str | None = Header(default=None)):
    authenticate(authorization)
    rel = body.source_path.replace("\\", "/")
    parts = rel.split("/")
    if (rel.startswith("/") or any(part in ("", ".", "..") for part in parts)
            or len(parts) > 8 or Path(rel).suffix.lower() not in {".cpp", ".cc", ".cxx"}):
        raise HTTPException(422, "Source must be a safe relative C++ source path")
    with connect() as db:
        change = db.execute("SELECT * FROM engineering_change_sets WHERE change_set_id=?", (change_set_id,)).fetchone()
        if change is None:
            raise HTTPException(404, "Code proposal not found")
        if change["status"] != "applied":
            raise HTTPException(409, "Only successfully applied proposals can be built")
        files = json.loads(change["files_json"])
        source = next((item for item in files if item.get("path") == rel), None)
        if source is None:
            raise HTTPException(422, "Source file must be one of the files in the approved proposal")
        if Path(rel).suffix.lower() not in {".cpp", ".cc", ".cxx"}:
            raise HTTPException(422, "M4.4 currently supports C++ source files only")
        digest = hashlib.sha256(source["content"].encode("utf-8")).hexdigest()
        execution_id = str(uuid4())
        db.execute("""INSERT INTO engineering_executions
          (execution_id,change_set_id,task_id,project_id,worker_id,source_path,expected_sha256,status,created_at)
          VALUES(?,?,?,?,?,?,?,'pending_approval',?)""",
          (execution_id, change_set_id, change["task_id"], change["project_id"], change["worker_id"],
           rel, digest, now()))
        record_event(db, change["task_id"], "build_execution_submitted_for_approval", "dashboard",
                     {"execution_id": execution_id, "change_set_id": change_set_id, "source_path": rel})
    return {"execution_id": execution_id, "status": "pending_approval",
            "message": "Build and run require a separate explicit approval."}


@app.get("/api/v1/engineering-executions")
def list_engineering_executions(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows = db.execute("""SELECT e.*,p.name project_name FROM engineering_executions e
          JOIN projects p ON p.project_id=e.project_id ORDER BY e.created_at DESC LIMIT 100""").fetchall()
    result = []
    for row in rows:
        item = dict(row)
        item["result"] = json.loads(item.pop("result_json") or "null")
        result.append(item)
    return result


@app.post("/api/v1/engineering-executions/{execution_id}/approve")
def approve_engineering_execution(execution_id: str, body: EngineeringExecutionDecision,
                                  authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT task_id,status FROM engineering_executions WHERE execution_id=?", (execution_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Execution request not found")
        if row["status"] != "pending_approval":
            raise HTTPException(409, "Only pending execution requests can be approved")
        db.execute("UPDATE engineering_executions SET status='approved',approved_at=? WHERE execution_id=?",
                   (now(), execution_id))
        record_event(db, row["task_id"], "build_execution_approved", "dashboard",
                     {"execution_id": execution_id, "comment": body.comment})
    return {"execution_id": execution_id, "status": "approved"}


@app.post("/api/v1/engineering-executions/{execution_id}/reject")
def reject_engineering_execution(execution_id: str, body: EngineeringExecutionDecision,
                                 authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT task_id,status FROM engineering_executions WHERE execution_id=?", (execution_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Execution request not found")
        if row["status"] != "pending_approval":
            raise HTTPException(409, "Only pending execution requests can be rejected")
        db.execute("UPDATE engineering_executions SET status='rejected',completed_at=?,result_json=? WHERE execution_id=?",
                   (now(), json.dumps({"comment": body.comment}), execution_id))
        record_event(db, row["task_id"], "build_execution_rejected", "dashboard",
                     {"execution_id": execution_id, "comment": body.comment})
    return {"execution_id": execution_id, "status": "rejected"}


# M4.5 — approval-gated, fixed-policy C++ test execution.
@app.post("/api/v1/engineering-changes/{change_set_id}/tests")
def create_engineering_test(change_set_id: str, body: EngineeringTestCreate, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    rel = body.test_source_path.replace("\\", "/")
    parts = rel.split("/")
    if rel.startswith("/") or any(part in ("", ".", "..") for part in parts) or len(parts) > 8 or Path(rel).suffix.lower() not in {".cpp", ".cc", ".cxx"}:
        raise HTTPException(422, "Test source must be a safe relative C++ source path")
    with connect() as db:
        change = db.execute("SELECT * FROM engineering_change_sets WHERE change_set_id=?", (change_set_id,)).fetchone()
        if change is None: raise HTTPException(404, "Code proposal not found")
        if change["status"] != "applied": raise HTTPException(409, "Only successfully applied proposals can be tested")
        files = json.loads(change["files_json"])
        source = next((item for item in files if item.get("path") == rel), None)
        if source is None: raise HTTPException(422, "Test source must be included in the applied proposal")
        digest = hashlib.sha256(source["content"].encode("utf-8")).hexdigest()
        test_id = str(uuid4())
        db.execute("""INSERT INTO engineering_tests (test_id,change_set_id,task_id,project_id,worker_id,test_type,test_source_path,expected_sha256,status,created_at) VALUES(?,?,?,?,?,?,?,?,'pending_approval',?)""", (test_id,change_set_id,change["task_id"],change["project_id"],change["worker_id"],body.test_type,rel,digest,now()))
        record_event(db, change["task_id"], "engineering_test_submitted_for_approval", "dashboard", {"test_id":test_id,"change_set_id":change_set_id,"test_type":body.test_type,"test_source_path":rel})
    return {"test_id":test_id,"status":"pending_approval","message":"Test execution requires separate explicit approval."}

@app.get("/api/v1/engineering-tests")
def list_engineering_tests(authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        rows=db.execute("SELECT t.*,p.name project_name FROM engineering_tests t JOIN projects p ON p.project_id=t.project_id ORDER BY t.created_at DESC LIMIT 100").fetchall()
    result=[]
    for row in rows:
        item=dict(row); item["result"]=json.loads(item.pop("result_json") or "null"); result.append(item)
    return result

@app.post("/api/v1/engineering-tests/{test_id}/approve")
def approve_engineering_test(test_id: str, body: EngineeringTestDecision, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row=db.execute("SELECT task_id,status FROM engineering_tests WHERE test_id=?",(test_id,)).fetchone()
        if row is None: raise HTTPException(404,"Test request not found")
        if row["status"]!="pending_approval": raise HTTPException(409,"Only pending test requests can be approved")
        db.execute("UPDATE engineering_tests SET status='approved',approved_at=? WHERE test_id=?",(now(),test_id))
        record_event(db,row["task_id"],"engineering_test_approved","dashboard",{"test_id":test_id,"comment":body.comment})
    return {"test_id":test_id,"status":"approved"}

@app.post("/api/v1/engineering-tests/{test_id}/reject")
def reject_engineering_test(test_id: str, body: EngineeringTestDecision, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row=db.execute("SELECT task_id,status FROM engineering_tests WHERE test_id=?",(test_id,)).fetchone()
        if row is None: raise HTTPException(404,"Test request not found")
        if row["status"]!="pending_approval": raise HTTPException(409,"Only pending test requests can be rejected")
        db.execute("UPDATE engineering_tests SET status='rejected',completed_at=?,result_json=? WHERE test_id=?",(now(),json.dumps({"comment":body.comment}),test_id))
        record_event(db,row["task_id"],"engineering_test_rejected","dashboard",{"test_id":test_id,"comment":body.comment})
    return {"test_id":test_id,"status":"rejected"}

@app.get("/api/v1/workers/{worker_id}/tests/next")
def next_engineering_test(worker_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization); expiry=(datetime.now(timezone.utc)+timedelta(seconds=180)).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        worker=db.execute("SELECT last_seen FROM workers WHERE worker_id=?",(worker_id,)).fetchone()
        if worker is None: raise HTTPException(404,"Worker not registered")
        if worker_status(worker["last_seen"])!="online": return {"test":None}
        db.execute("UPDATE engineering_tests SET status='approved',claimed_by=NULL,lease_expires_at=NULL WHERE status='running' AND lease_expires_at IS NOT NULL AND lease_expires_at < ?",(now(),))
        row=db.execute("SELECT * FROM engineering_tests WHERE worker_id=? AND status='approved' ORDER BY created_at LIMIT 1",(worker_id,)).fetchone()
        if row is None: return {"test":None}
        db.execute("UPDATE engineering_tests SET status='running',claimed_by=?,lease_expires_at=? WHERE test_id=? AND status='approved'",(worker_id,expiry,row["test_id"]))
        record_event(db,row["task_id"],"engineering_test_claimed",worker_id,{"test_id":row["test_id"]})
        project=db.execute("SELECT worker_workspaces_json FROM projects WHERE project_id=?",(row["project_id"],)).fetchone()
        workspace=json.loads(project["worker_workspaces_json"] or "{}").get(worker_id) if project else None
        if not workspace:
            db.execute("UPDATE engineering_tests SET status='failed',completed_at=?,result_json=? WHERE test_id=?",(now(),json.dumps({"error":"No workspace mapping for assigned worker"}),row["test_id"]))
            return {"test":None}
        return {"test":{"test_id":row["test_id"],"worker_id":worker_id,"workspace":workspace,"test_type":row["test_type"],"test_source_path":row["test_source_path"],"expected_sha256":row["expected_sha256"]}}

@app.post("/api/v1/workers/{worker_id}/tests/result")
def engineering_test_result(worker_id: str, body: EngineeringTestResult, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row=db.execute("SELECT task_id,status,claimed_by FROM engineering_tests WHERE test_id=?",(body.test_id,)).fetchone()
        if row is None: raise HTTPException(404,"Test request not found")
        if body.worker_id!=worker_id or row["claimed_by"]!=worker_id or row["status"]!="running": raise HTTPException(409,"Test request is not leased to this worker")
        db.execute("UPDATE engineering_tests SET status=?,completed_at=?,result_json=?,lease_expires_at=NULL WHERE test_id=?",("completed" if body.status=="completed" else "failed",now(),json.dumps(body.result),body.test_id))
        record_event(db,row["task_id"],"engineering_test_"+body.status,worker_id,{"test_id":body.test_id,"result":body.result})
    return {"test_id":body.test_id,"status":body.status}


@app.get("/api/v1/workers/{worker_id}/executions/next")
def next_engineering_execution(worker_id: str, authorization: str | None = Header(default=None)):
    authenticate(authorization)
    expiry = (datetime.now(timezone.utc) + timedelta(seconds=180)).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        worker = db.execute("SELECT last_seen FROM workers WHERE worker_id=?", (worker_id,)).fetchone()
        if worker is None:
            raise HTTPException(404, "Worker not registered")
        if worker_status(worker["last_seen"]) != "online":
            return {"execution": None}
        db.execute("""UPDATE engineering_executions SET status='approved',claimed_by=NULL,lease_expires_at=NULL
          WHERE status='running' AND lease_expires_at IS NOT NULL AND lease_expires_at < ?""", (now(),))
        row = db.execute("""SELECT * FROM engineering_executions
          WHERE worker_id=? AND status='approved' ORDER BY created_at LIMIT 1""", (worker_id,)).fetchone()
        if row is None:
            return {"execution": None}
        db.execute("""UPDATE engineering_executions SET status='running',claimed_by=?,lease_expires_at=?
          WHERE execution_id=? AND status='approved'""", (worker_id, expiry, row["execution_id"]))
        record_event(db, row["task_id"], "build_execution_claimed", worker_id,
                     {"execution_id": row["execution_id"]})
        project = db.execute("SELECT worker_workspaces_json FROM projects WHERE project_id=?",
                             (row["project_id"],)).fetchone()
        workspace = json.loads(project["worker_workspaces_json"] or "{}").get(worker_id) if project else None
        if not workspace:
            db.execute("UPDATE engineering_executions SET status='failed',completed_at=?,result_json=? WHERE execution_id=?",
                       (now(), json.dumps({"error": "No workspace mapping for assigned worker"}), row["execution_id"]))
            return {"execution": None}
        return {"execution": {"execution_id": row["execution_id"], "worker_id": worker_id,
          "workspace": workspace, "source_path": row["source_path"], "expected_sha256": row["expected_sha256"]}}


@app.post("/api/v1/workers/{worker_id}/executions/result")
def engineering_execution_result(worker_id: str, body: EngineeringExecutionResult,
                                 authorization: str | None = Header(default=None)):
    authenticate(authorization)
    with connect() as db:
        row = db.execute("SELECT task_id,status,claimed_by FROM engineering_executions WHERE execution_id=?",
                         (body.execution_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "Execution request not found")
        if body.worker_id != worker_id or row["claimed_by"] != worker_id or row["status"] != "running":
            raise HTTPException(409, "Execution request is not leased to this worker")
        result_json = json.dumps(body.result)
        db.execute("""UPDATE engineering_executions SET status=?,completed_at=?,result_json=?,lease_expires_at=NULL
          WHERE execution_id=?""", ("completed" if body.status == "completed" else "failed",
          now(), result_json, body.execution_id))
        record_event(db, row["task_id"], "build_execution_" + body.status, worker_id,
                     {"execution_id": body.execution_id, "result": body.result})
    return {"execution_id": body.execution_id, "status": body.status}

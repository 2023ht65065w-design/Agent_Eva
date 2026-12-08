"""Local Ollama-compatible inference adapter for Agent_Eva M3.

No cloud fallback is implemented. The server talks only to the configured local/private
runtime URL. All inference requests use the same persisted global execution lease.
"""
from __future__ import annotations

import json
import os
import ipaddress
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from uuid import uuid4
from urllib.parse import urlsplit

from .database import connect

DEFAULT_RUNTIME_URL = "http://127.0.0.1:11434"
DEFAULT_TIMEOUT_SECONDS = 120
LEASE_SECONDS = 180


def runtime_url() -> str:
    return os.getenv("AGENT_EVA_OLLAMA_URL", DEFAULT_RUNTIME_URL).rstrip("/")


def configured_model() -> str:
    return os.getenv("AGENT_EVA_MODEL", "").strip()


def _validate_private_endpoint(url: str) -> None:
    parsed = urlsplit(url)
    host = parsed.hostname or ""
    if parsed.scheme != "http" or not host:
        raise RuntimeError("Local runtime URL must use http:// and include a host")
    if host == "localhost" or host.endswith(".local") or "." not in host:
        return
    try:
        address = ipaddress.ip_address(host)
    except ValueError as exc:
        raise RuntimeError("Runtime host must be localhost, a private-LAN hostname, or a private IP address") from exc
    if not (address.is_private or address.is_loopback or address.is_link_local):
        raise RuntimeError("Runtime IP must be private, loopback or link-local; public endpoints are not allowed")


def request_json(path: str, payload: dict | None = None, timeout: int = 5) -> dict:
    url = runtime_url()
    _validate_private_endpoint(url)
    url += path
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    request = urllib.request.Request(
        url, data=data, headers={"Content-Type": "application/json"} if data is not None else {},
        method="POST" if data is not None else "GET",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
        parsed = json.loads(body or b"{}")
        if not isinstance(parsed, dict):
            raise RuntimeError("Local model runtime returned an unexpected response")
        return parsed
    except urllib.error.HTTPError as exc:
        detail = exc.read(2048).decode("utf-8", errors="replace")
        raise RuntimeError(f"Local model runtime HTTP {exc.code}: {detail}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(f"Local model runtime is unavailable at {url}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError("Local model runtime returned invalid JSON") from exc


def runtime_status() -> dict:
    try:
        body = request_json("/api/tags", timeout=3)
        models = [
            {"name": item.get("name", ""), "size": item.get("size")}
            for item in body.get("models", []) if isinstance(item, dict)
        ]
        selected = configured_model()
        return {
            "provider": "ollama",
            "available": True,
            "endpoint": runtime_url(),
            "configured_model": selected or None,
            "model_configured": bool(selected),
            "models": models,
            "message": "Local runtime reachable",
        }
    except RuntimeError as exc:
        return {
            "provider": "ollama",
            "available": False,
            "endpoint": runtime_url(),
            "configured_model": configured_model() or None,
            "model_configured": bool(configured_model()),
            "models": [],
            "message": str(exc),
        }


def acquire_global_inference_lease() -> tuple[str | None, int]:
    """Atomically acquire the one platform-wide inference permit.

    Returns (owner_id, fencing_token); (None, token) means another inference owns it.
    """
    owner = str(uuid4())
    now = datetime.now(timezone.utc)
    expires = (now + timedelta(seconds=LEASE_SECONDS)).isoformat()
    with connect() as db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT owner_id, lease_expires_at, fencing_token FROM ai_execution_lock WHERE lock_id=1"
        ).fetchone()
        if row is None:
            db.execute(
                "INSERT INTO ai_execution_lock(lock_id,owner_id,lease_expires_at,fencing_token) VALUES(1,?,?,1)",
                (owner, expires),
            )
            return owner, 1
        try:
            old_expiry = datetime.fromisoformat(row["lease_expires_at"])
            if old_expiry.tzinfo is None:
                old_expiry = old_expiry.replace(tzinfo=timezone.utc)
        except (TypeError, ValueError):
            old_expiry = now - timedelta(seconds=1)
        if row["owner_id"] and old_expiry > now:
            return None, int(row["fencing_token"])
        token = int(row["fencing_token"]) + 1
        db.execute(
            """UPDATE ai_execution_lock SET owner_id=?,lease_expires_at=?,fencing_token=?
               WHERE lock_id=1""",
            (owner, expires, token),
        )
        return owner, token


def release_global_inference_lease(owner: str) -> None:
    with connect() as db:
        db.execute(
            "UPDATE ai_execution_lock SET owner_id=NULL,lease_expires_at=NULL WHERE lock_id=1 AND owner_id=?",
            (owner,),
        )


def generate(model: str, prompt: str, system: str | None = None) -> dict:
    payload = {"model": model, "prompt": prompt, "stream": False}
    if system:
        payload["system"] = system
    return request_json("/api/generate", payload, timeout=DEFAULT_TIMEOUT_SECONDS)

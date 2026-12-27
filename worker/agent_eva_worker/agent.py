import ctypes
import hashlib
import subprocess
import tempfile
import os
import platform
import shutil
import socket
import time
from pathlib import Path

import requests


def _split_roots(value):
    """Accept the native path separator and semicolons on either OS."""
    if isinstance(value, (list, tuple)):
        return [str(item).strip() for item in value if str(item).strip()]
    raw = str(value or "")
    items = raw.replace(";", os.pathsep).split(os.pathsep)
    return [item.strip() for item in items if item.strip()]


def _memory_bytes():
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong),
                ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong),
                ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong),
                ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong),
                ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]

        try:
            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullTotalPhys)
        except (AttributeError, OSError):
            pass
    if hasattr(os, "sysconf"):
        try:
            pages = os.sysconf("SC_PHYS_PAGES")
            page_size = os.sysconf("SC_PAGE_SIZE")
            if pages > 0 and page_size > 0:
                return int(pages * page_size)
        except (ValueError, OSError):
            pass
    return None



def _memory_available_bytes():
    if os.name == "nt":
        class MemoryStatus(ctypes.Structure):
            _fields_ = [
                ("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
            ]
        try:
            status = MemoryStatus()
            status.dwLength = ctypes.sizeof(status)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
                return int(status.ullAvailPhys)
        except (AttributeError, OSError):
            return None
    if hasattr(os, "sysconf"):
        try:
            return int(os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE"))
        except (ValueError, OSError, AttributeError):
            return None
    return None


def _cpu_load():
    try:
        if hasattr(os, "getloadavg"):
            return round(os.getloadavg()[0] / max(os.cpu_count() or 1, 1), 3)
    except (OSError, AttributeError):
        pass
    return None


def _gpu_metadata():
    executable = shutil.which("nvidia-smi")
    if not executable:
        return {"available": False, "vendor": None, "name": None, "memory_total_bytes": None}
    try:
        import subprocess
        result = subprocess.run(
            [executable, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=2, check=True,
        )
        name, memory_mb = [part.strip() for part in result.stdout.strip().splitlines()[0].split(",", 1)]
        return {"available": True, "vendor": "NVIDIA", "name": name,
                "memory_total_bytes": int(float(memory_mb) * 1024 * 1024)}
    except Exception:
        return {"available": False, "vendor": "NVIDIA", "name": None, "memory_total_bytes": None}

def collect_host_metadata(workspace_root=None, gpu_metadata=None):
    tool_names = ("python3", "python", "git", "cmake", "ninja", "gcc", "g++", "clang", "clang++", "pytest", "node", "npm", "bwrap")
    disk = None
    if workspace_root:
        try:
            usage = shutil.disk_usage(workspace_root)
            disk = {"total_bytes": usage.total, "free_bytes": usage.free}
        except OSError:
            disk = None
    return {
        "platform": platform.platform(),
        "system": platform.system(),
        "release": platform.release(),
        "machine": platform.machine(),
        "python_version": platform.python_version(),
        "cpu_count": os.cpu_count(),
        "cpu_model": platform.processor() or None,
        "cpu_load_normalized": _cpu_load(),
        "memory_bytes": _memory_bytes(),
        "memory_available_bytes": _memory_available_bytes(),
        "disk": disk,
        "gpu": gpu_metadata if gpu_metadata is not None else _gpu_metadata(),
        "nvidia_smi_path": shutil.which("nvidia-smi"),
        "available_tools": {name: shutil.which(name) is not None for name in tool_names},
        "capabilities_version": 1,
    }


class Worker:
    def __init__(self, server_url=None, token=None, worker_id=None, name=None, roots=None, session=None):
        self.server_url = (server_url or os.getenv("AGENT_EVA_SERVER_URL", "")).rstrip("/")
        self.token = token or os.getenv("AGENT_EVA_SHARED_TOKEN", "")
        self.worker_id = worker_id or os.getenv("AGENT_EVA_WORKER_ID", socket.gethostname().lower())
        self.name = name or os.getenv("AGENT_EVA_WORKER_NAME", socket.gethostname())
        root_value = roots if roots is not None else os.getenv("AGENT_EVA_WORKSPACE_ROOTS", "")
        self.roots = [Path(path).expanduser().resolve() for path in _split_roots(root_value)]
        self.session = session or requests.Session()
        self.session.headers.update({"Authorization": f"Bearer {self.token}"})
        self.metadata = collect_host_metadata(self.roots[0] if self.roots else None)
        self.metadata["workspace_roots"] = [str(p) for p in self.roots]
        self._workspace_validation = {}
        self._gpu_metadata_cache = self.metadata.get("gpu")
        self._gpu_metadata_checked_at = time.monotonic()

    def validate_config(self):
        if not self.server_url or not self.token or not self.roots:
            raise ValueError(
                "Set AGENT_EVA_SERVER_URL, AGENT_EVA_SHARED_TOKEN and at least one AGENT_EVA_WORKSPACE_ROOTS path"
            )
        if not all(path.exists() and path.is_dir() for path in self.roots):
            raise ValueError("Every configured workspace root must exist and be a directory")

    def allowed_workspace(self, workspace):
        candidate = Path(workspace).expanduser().resolve()
        for root in self.roots:
            try:
                candidate.relative_to(root)
                return candidate
            except ValueError:
                continue
        raise ValueError("Workspace is outside configured worker roots")

    def register(self):
        self.validate_config()
        response = self.session.post(
            f"{self.server_url}/api/v1/workers/register",
            json={"worker_id": self.worker_id, "name": self.name, "metadata": self.metadata},
            timeout=10,
        )
        response.raise_for_status()
        return response.json()

    def heartbeat(self):
        current = time.monotonic()
        if current - self._gpu_metadata_checked_at >= 300:
            self.metadata = collect_host_metadata(self.roots[0] if self.roots else None)
            self._gpu_metadata_cache = self.metadata.get("gpu")
            self._gpu_metadata_checked_at = current
        else:
            self.metadata = collect_host_metadata(
                self.roots[0] if self.roots else None,
                gpu_metadata=self._gpu_metadata_cache,
            )
        self.metadata["workspace_roots"] = [str(p) for p in self.roots]
        self.metadata["workspace_validation"] = self._workspace_validation
        response = self.session.post(
            f"{self.server_url}/api/v1/workers/{self.worker_id}/heartbeat",
            json={"metadata": self.metadata}, timeout=10
        )
        response.raise_for_status()
        body = response.json()
        checks = body.get("workspace_checks", [])
        updated = {}
        for check in checks:
            project_id = check.get("project_id")
            path = check.get("workspace", "")
            try:
                candidate = self.allowed_workspace(path)
                exists = candidate.is_dir()
                accessible = exists and os.access(candidate, os.R_OK | os.W_OK)
                updated[project_id] = {
                    "workspace": str(candidate), "exists": exists,
                    "accessible": accessible, "checked_at": time.time()
                }
            except (OSError, ValueError) as exc:
                updated[project_id] = {
                    "workspace": path, "exists": False, "accessible": False,
                    "error": str(exc), "checked_at": time.time()
                }
        self._workspace_validation = updated
        return body

    def poll_once(self):
        response = self.session.get(
            f"{self.server_url}/api/v1/workers/{self.worker_id}/tasks/next", timeout=10
        )
        response.raise_for_status()
        task = response.json().get("task")
        if task is None:
            return None
        try:
            if task["task_type"] != "ping":
                raise ValueError("Unsupported task type in M0")
            self.allowed_workspace(task["workspace"])
            result = {
                "message": "pong",
                "worker_id": self.worker_id,
                "workspace_validated": True,
                "system": platform.system(),
                "platform": platform.platform(),
            }
            status = "completed"
        except Exception as exc:
            result = {"error": str(exc)}
            status = "failed"
        response = self.session.post(
            f"{self.server_url}/api/v1/tasks/result",
            json={
                "task_id": task["task_id"],
                "worker_id": self.worker_id,
                "status": status,
                "result": result,
            },
            timeout=10,
        )
        response.raise_for_status()
        return {"task_id": task["task_id"], "status": status, "result": result}

    def apply_approved_change_once(self):
        """Apply an explicitly approved, create-new-files-only proposal; never runs commands."""
        response = self.session.get(
            f"{self.server_url}/api/v1/workers/{self.worker_id}/engineering-changes/next", timeout=10
        )
        response.raise_for_status()
        change = response.json().get("change")
        if change is None:
            return None
        change_id = change["change_set_id"]
        created = []
        try:
            workspace = self.allowed_workspace(change["workspace"])
            files = change.get("files") or []
            if not files or len(files) > 8:
                raise ValueError("Invalid approved change file count")
            total = 0
            validated = []
            for item in files:
                rel = item.get("path", "").replace("\\", "/")
                parts = rel.split("/")
                suffix = Path(rel).suffix.lower()
                allowed_suffixes = {".c", ".cc", ".cpp", ".cxx", ".h", ".hh", ".hpp", ".hxx", ".py",
                                    ".txt", ".md", ".json", ".yaml", ".yml", ".toml", ".cmake", ".xml",
                                    ".qml", ".ui", ".js", ".ts", ".css", ".html", ".rs", ".go", ".java",
                                    ".kt", ".cs", ".sql", ".ini", ".cfg"}
                blocked_names = {".env", ".env.local", "id_rsa", "id_ed25519", "credentials.json", "secrets.json"}
                if (not rel or rel.startswith("/") or any(x in ("", ".", "..") for x in parts)
                        or any(x.lower() in (".git", ".venv", "__pycache__", "node_modules") for x in parts)
                        or any(x.lower() in blocked_names or x.lower().startswith(".env.") for x in parts)
                        or (suffix not in allowed_suffixes and parts[-1] not in {"Makefile", "CMakeLists.txt"})):
                    raise ValueError(f"Unsafe relative path: {rel!r}")
                content = item.get("content")
                if not isinstance(content, str) or not content:
                    raise ValueError(f"Invalid file content for {rel}")
                data = content.encode("utf-8")
                total += len(data)
                if len(data) > 131072 or total > 524288:
                    raise ValueError("Approved proposal exceeds file/total size limits")
                target = workspace.joinpath(*parts)
                # Walk one directory at a time: never mkdir through a pre-existing symlink.
                current = workspace
                for part in parts[:-1]:
                    current = current / part
                    if current.is_symlink():
                        raise ValueError(f"Symlink directory is not allowed: {rel}")
                    if current.exists() and not current.is_dir():
                        raise ValueError(f"Parent path is not a directory: {rel}")
                    if not current.exists():
                        current.mkdir()
                parent = target.parent
                if target.is_symlink() or target.exists():
                    raise FileExistsError(f"Target already exists; overwrite is not permitted: {rel}")
                if not parent.resolve().is_relative_to(workspace):
                    raise ValueError(f"Target escapes workspace: {rel}")
                validated.append((target, data, rel))
            for target, data, rel in validated:
                fd = os.open(str(target), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
                try:
                    with os.fdopen(fd, "wb") as stream:
                        stream.write(data)
                        stream.flush()
                        os.fsync(stream.fileno())
                except Exception:
                    try:
                        target.unlink(missing_ok=True)
                    except OSError:
                        pass
                    raise
                created.append(str(target.relative_to(workspace)))
            result = {"created_files": created, "workspace": str(workspace), "commands_executed": False}
            status = "applied"
        except Exception as exc:
            # Roll back only files created by this proposal.
            for relative in reversed(created):
                try:
                    (workspace / relative).unlink(missing_ok=True)
                except (OSError, UnboundLocalError):
                    pass
            result = {"error": str(exc), "created_files_rolled_back": created, "commands_executed": False}
            status = "failed"
        response = self.session.post(
            f"{self.server_url}/api/v1/workers/{self.worker_id}/engineering-changes/result",
            json={"change_set_id": change_id, "worker_id": self.worker_id, "status": status, "result": result},
            timeout=15,
        )
        response.raise_for_status()
        return {"change_set_id": change_id, "status": status, "result": result}

    def execute_approved_build_once(self):
        """Build one approved C++ source with fixed flags and run it in a fail-closed bubblewrap sandbox."""
        response = self.session.get(
            f"{self.server_url}/api/v1/workers/{self.worker_id}/executions/next", timeout=10
        )
        response.raise_for_status()
        job = response.json().get("execution")
        if job is None:
            return None
        execution_id = job["execution_id"]
        result = {}
        status = "failed"
        try:
            if os.name != "posix" or platform.system() != "Linux":
                raise RuntimeError("M4.4 execution currently requires Linux")
            workspace = self.allowed_workspace(job.get("workspace", self._workspace_for_execution(job)))
            rel = str(job["source_path"]).replace("\\", "/")
            parts = rel.split("/")
            if (not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts)
                    or Path(rel).suffix.lower() not in {".cpp", ".cc", ".cxx"}):
                raise ValueError("Unsafe or unsupported C++ source path")
            source = workspace.joinpath(*parts)
            current = workspace
            for part in parts:
                current = current / part
                if current.is_symlink():
                    raise ValueError("Symlink traversal is not allowed for execution sources")
            if not source.is_file() or not source.resolve().is_relative_to(workspace):
                raise ValueError("Source file is missing or outside workspace")
            digest = hashlib.sha256(source.read_bytes()).hexdigest()
            if digest != job["expected_sha256"]:
                raise ValueError("Source file hash differs from the approved proposal")
            compiler = shutil.which("g++")
            if not compiler:
                raise RuntimeError("g++ is not installed; install build-essential on this worker")
            sandbox = shutil.which("bwrap")
            if not sandbox:
                raise RuntimeError("bubblewrap (bwrap) is required; execution is disabled until it is installed")
            # Keep build artifacts in a dedicated writable host temp directory that is
            # bind-mounted into the sandbox. Compiler scratch files go to a separate
            # private tmpfs so the read-only project workspace stays untouched.
            with tempfile.TemporaryDirectory(prefix="agent-eva-m44-", dir="/var/tmp") as temp:
                binary = str(Path(temp) / "program")
                build_cmd = [sandbox, "--die-with-parent", "--unshare-net", "--ro-bind", "/", "/",
                             "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
                             "--bind", temp, temp,
                             "--chdir", str(workspace), "--setenv", "HOME", "/nonexistent",
                             "--setenv", "TMPDIR", "/tmp",
                             "--setenv", "PATH", os.path.dirname(compiler) + ":/usr/bin:/bin",
                             compiler, "-std=c++17", "-Wall", "-Wextra", "-Wpedantic",
                             "-O2", str(source), "-o", binary]
                build = subprocess.run(build_cmd, cwd=str(workspace), stdin=subprocess.DEVNULL,
                                       capture_output=True, text=True, timeout=60, check=False,
                                       env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
                result["build"] = {
                    "command": ["g++", "-std=c++17", "-Wall", "-Wextra", "-Wpedantic", "-O2",
                                rel, "-o", "<temporary-artifact>"],
                    "exit_code": build.returncode,
                    "stdout": build.stdout[-32768:],
                    "stderr": build.stderr[-32768:],
                    "duration_limit_seconds": 60,
                }
                if build.returncode != 0:
                    raise RuntimeError("C++ build failed")
                # Read-only host filesystem, isolated network, private /tmp; no shell and no user arguments.
                # Bubblewrap bind destinations must already exist inside the sandbox.
                # /opt/agent-eva-artifact is not guaranteed to exist on the host, and
                # the root filesystem is read-only here. Create the mountpoint inside
                # the private writable /tmp, then expose only the compiled artifact
                # read-only to the runtime process.
                run_cmd = [sandbox, "--die-with-parent", "--unshare-net", "--ro-bind", "/", "/",
                           "--dev", "/dev", "--proc", "/proc", "--tmpfs", "/tmp",
                           "--dir", "/tmp/agent-eva-artifact",
                           "--ro-bind", temp, "/tmp/agent-eva-artifact",
                           "--chdir", str(workspace), "--setenv", "HOME", "/nonexistent",
                           "--setenv", "TMPDIR", "/tmp",
                           "--setenv", "PATH", "/usr/bin:/bin",
                           "/tmp/agent-eva-artifact/program"]
                run = subprocess.run(run_cmd, cwd=str(workspace), stdin=subprocess.DEVNULL,
                                     capture_output=True, text=True, timeout=10, check=False,
                                     env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"})
                result["execution"] = {
                    "exit_code": run.returncode,
                    "stdout": run.stdout[-32768:],
                    "stderr": run.stderr[-32768:],
                    "timeout_seconds": 10,
                    "sandbox": "bubblewrap: read-only filesystem, isolated network, private /tmp",
                }
                status = "completed" if run.returncode == 0 else "failed"
                result["message"] = "Build and sandboxed execution completed" if status == "completed" else "Program returned a non-zero exit code"
        except subprocess.TimeoutExpired as exc:
            result["error"] = "Build or execution timed out"
            result["stdout"] = (exc.stdout or b"").decode(errors="replace")[-32768:] if isinstance(exc.stdout, bytes) else str(exc.stdout or "")[-32768:]
            result["stderr"] = (exc.stderr or b"").decode(errors="replace")[-32768:] if isinstance(exc.stderr, bytes) else str(exc.stderr or "")[-32768:]
        except Exception as exc:
            result["error"] = str(exc)
        response = self.session.post(
            f"{self.server_url}/api/v1/workers/{self.worker_id}/executions/result",
            json={"execution_id": execution_id, "worker_id": self.worker_id,
                  "status": status, "result": result}, timeout=15,
        )
        response.raise_for_status()
        return {"execution_id": execution_id, "status": status, "result": result}

    def execute_approved_test_once(self):
        """Compile and run one approved C++ test source with fixed policy inside Bubblewrap."""
        response = self.session.get(f"{self.server_url}/api/v1/workers/{self.worker_id}/tests/next", timeout=10)
        response.raise_for_status()
        job = response.json().get("test")
        if job is None: return None
        test_id=job["test_id"]; result={}; status="failed"
        try:
            if os.name != "posix" or platform.system() != "Linux": raise RuntimeError("M4.5 tests currently require Linux")
            workspace=self.allowed_workspace(job["workspace"])
            rel=str(job["test_source_path"]).replace("\\","/"); parts=rel.split("/")
            if rel.startswith("/") or any(x in ("", ".", "..") for x in parts) or Path(rel).suffix.lower() not in {".cpp", ".cc", ".cxx"}: raise ValueError("Unsafe or unsupported C++ test source path")
            source=workspace.joinpath(*parts); current=workspace
            for part in parts:
                current=current/part
                if current.is_symlink(): raise ValueError("Symlink traversal is not allowed for test sources")
            if not source.is_file() or not source.resolve().is_relative_to(workspace): raise ValueError("Test source is missing or outside workspace")
            digest=hashlib.sha256(source.read_bytes()).hexdigest()
            if digest!=job["expected_sha256"]: raise ValueError("Test source hash differs from approved proposal")
            compiler=shutil.which("g++"); sandbox=shutil.which("bwrap")
            if not compiler: raise RuntimeError("g++ is not installed on this worker")
            if not sandbox: raise RuntimeError("bubblewrap (bwrap) is required; test execution is disabled")
            with tempfile.TemporaryDirectory(prefix="agent-eva-m45-",dir="/var/tmp") as temp:
                binary=str(Path(temp)/"test-program")
                build_cmd=[sandbox,"--die-with-parent","--unshare-net","--ro-bind","/","/","--dev","/dev","--proc","/proc","--tmpfs","/tmp","--bind",temp,temp,"--chdir",str(workspace),"--setenv","HOME","/nonexistent","--setenv","TMPDIR","/tmp","--setenv","PATH",os.path.dirname(compiler)+":/usr/bin:/bin",compiler,"-std=c++17","-Wall","-Wextra","-Wpedantic","-O0",str(source),"-o",binary]
                build=subprocess.run(build_cmd,cwd=str(workspace),stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=60,check=False,env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"})
                result["build"]={"exit_code":build.returncode,"stdout":build.stdout[-32768:],"stderr":build.stderr[-32768:],"timeout_seconds":60}
                if build.returncode!=0: raise RuntimeError("C++ test build failed")
                run_cmd=[sandbox,"--die-with-parent","--unshare-net","--ro-bind","/","/","--dev","/dev","--proc","/proc","--tmpfs","/tmp","--dir","/tmp/agent-eva-test-artifact","--ro-bind",temp,"/tmp/agent-eva-test-artifact","--chdir",str(workspace),"--setenv","HOME","/nonexistent","--setenv","TMPDIR","/tmp","--setenv","PATH","/usr/bin:/bin","/tmp/agent-eva-test-artifact/test-program"]
                run=subprocess.run(run_cmd,cwd=str(workspace),stdin=subprocess.DEVNULL,capture_output=True,text=True,timeout=30,check=False,env={"PATH":"/usr/bin:/bin","LANG":"C.UTF-8"})
                result["test"]={"type":job["test_type"],"exit_code":run.returncode,"stdout":run.stdout[-32768:],"stderr":run.stderr[-32768:],"timeout_seconds":30,"sandbox":"bubblewrap: read-only filesystem, isolated network, private /tmp"}
                status="completed" if run.returncode==0 else "failed"
                result["message"]="Test run passed" if status=="completed" else "Test program returned a non-zero exit code"
        except subprocess.TimeoutExpired as exc:
            result["error"]="Test build or execution timed out"; result["stdout"]=str(exc.stdout or "")[-32768:]; result["stderr"]=str(exc.stderr or "")[-32768:]
        except Exception as exc: result["error"]=str(exc)
        response=self.session.post(f"{self.server_url}/api/v1/workers/{self.worker_id}/tests/result",json={"test_id":test_id,"worker_id":self.worker_id,"status":status,"result":result},timeout=15)
        response.raise_for_status()
        return {"test_id":test_id,"status":status,"result":result}

    def _workspace_for_execution(self, job):
        # M4.4 API returns a worker-relative workspace only after a project mapping is verified.
        # Older server payloads are intentionally rejected instead of guessing a workspace.
        workspace = job.get("workspace")
        if not workspace:
            raise ValueError("Execution payload did not include a project workspace")
        return workspace

    def run_forever(self, poll_seconds=3, heartbeat_seconds=15, registration_seconds=60):
        self.validate_config()
        print(f"Agent_Eva worker {self.worker_id} connecting to {self.server_url}")
        registered = False
        last_registration = 0.0
        last_heartbeat = 0.0
        while True:
            try:
                current = time.monotonic()
                if not registered or current - last_registration >= registration_seconds:
                    self.register()
                    registered = True
                    last_registration = current
                    print(f"Worker registered: {self.worker_id}")
                if current - last_heartbeat >= heartbeat_seconds:
                    self.heartbeat()
                    last_heartbeat = current
                change_outcome = self.apply_approved_change_once()
                if change_outcome:
                    print(change_outcome)
                execution_outcome = self.execute_approved_build_once()
                if execution_outcome:
                    print(execution_outcome)
                test_outcome = self.execute_approved_test_once()
                if test_outcome:
                    print(test_outcome)
                outcome = self.poll_once()
                if outcome:
                    print(outcome)
            except requests.HTTPError as exc:
                status_code = exc.response.status_code if exc.response is not None else None
                if status_code == 404:
                    # A server restart can clear an in-memory registration state only if
                    # its database was replaced; register again on the next poll cycle.
                    registered = False
                print(f"HTTP error: {exc}")
            except requests.RequestException as exc:
                print(f"Network error: {exc}")
            time.sleep(poll_seconds)

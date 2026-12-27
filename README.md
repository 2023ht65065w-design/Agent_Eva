# Agent_Eva — M4.4 Controlled Build and Execution

**Architecture:** local-first distributed engineering platform  
**Control plane:** Alienware Ubuntu laptop  
**Workers:** Alienware local worker; HP Ubuntu is reserved as a future additional worker  
**Dashboard:** browser on Alienware or iPad over the trusted private LAN

M4.3 adds local Ollama code-proposal generation for M4.2-approved engineering tasks, dashboard review, a second explicit approval and constrained worker-side creation of new files. The release retains the existing project/workspace management, worker registration, local Ollama runtime and VS Code integration while preserving the frozen Alienware-control-plane / worker-initiated architecture.

> **M4.3 safety boundary:** generated proposals are never written during generation. A separate explicit approval is required before a worker creates new files inside its registered workspace. Existing files cannot be overwritten. No shell commands, builds, tests, deployments or cloud inference are enabled. Workspace path validation is a guardrail, not a security sandbox.

## 1. Alienware Ubuntu — first-time setup

Extract the package, open a terminal in the `Agent_Eva` folder, then run:

```bash
chmod +x agent_eva.sh run_tests.sh check_health.sh start_server.sh start_hp_worker.sh start_alienware_worker.sh
./agent_eva.sh setup
./agent_eva.sh init
```

`setup` creates the Python virtual environments and installs server/worker dependencies. `init` creates the shared token once at `~/.config/agent_eva/shared_token`; it will not overwrite an existing token. The token is a credential. Do not commit it or share screenshots containing it.

The server database is stored at `~/.local/share/agent_eva/agent_eva.db`, outside the source tree. When upgrading in-place, the launcher automatically copies the existing `server/agent_eva.db` to this location if the new database does not exist. If you extract into a separate new folder, copy your old database into the new data location before starting the server.

## 2. Start the Alienware server and local worker

Open **Terminal 1** in the `Agent_Eva` folder:

```bash
./agent_eva.sh server
```

The launcher starts the local Ollama service if its API is not already reachable, then starts the Agent_Eva server. It sets `AGENT_EVA_OLLAMA_URL` to `http://127.0.0.1:11434` and defaults `AGENT_EVA_MODEL` to `qwen3-coder:30b`. It does not download models automatically; if the selected model is missing, run `ollama pull qwen3-coder:30b` once on Alienware. If Ollama is already running as a system service, the launcher reuses it. If the launcher started Ollama itself, it stops that process when the server exits.

The server listens on `0.0.0.0:8765` by default so trusted LAN devices can reach it. Keep the terminal open.

Open **Terminal 2** in the same folder:

```bash
./agent_eva.sh alienware-worker
```

This starts the Alienware local worker as a separate process. It defaults to `http://127.0.0.1:8765` and does not prompt for a LAN address.

Optional: set `AGENT_EVA_HOST`, `AGENT_EVA_PORT`, `AGENT_EVA_DB_PATH`, `AGENT_EVA_WORKSPACE_ROOTS` or worker identity variables before launching if you need custom values.

## 3. Open the dashboard on iPad or another device

Find the Alienware LAN address:

```bash
hostname -I
```

Open Safari and visit `http://ALIENWARE_LAN_IP:8765/`. Replace `ALIENWARE_LAN_IP` with the actual private address. Keep all devices on the trusted home/office LAN. Do not configure public port forwarding.

To connect the dashboard, enter the shared token. On Alienware, display it as a QR code:

```bash
sudo apt install -y qrencode
qrencode -t ANSIUTF8 < "$HOME/.config/agent_eva/shared_token"
```

Scan with the iPad camera or a QR scanner that displays plain text, copy the token, and paste it into the dashboard. Treat the QR code exactly like a password. The dashboard keeps the token only in the current browser tab session.

Check server health from Alienware:

```bash
./agent_eva.sh health
```

## 4. Future HP Ubuntu worker

HP is currently inactive. After development, copy the same release and shared token to HP. Ensure the HP workspace root exists and the Alienware server is reachable over the trusted LAN. On HP, run:

```bash
./agent_eva.sh setup
AGENT_EVA_SERVER_URL=http://ALIENWARE_LAN_IP:8765 ./agent_eva.sh hp-worker
```

If `AGENT_EVA_SERVER_URL` is omitted, the launcher prompts for the Alienware server LAN address. HP remains a worker only; it must not start a server or Ollama instance.

## 5. One-command operations reference

Run these from the repository root on Alienware Ubuntu:

| Command | Purpose |
|---|---|
| `./agent_eva.sh setup` | Install/update both Python environments |
| `./agent_eva.sh init` | Create token if missing and prepare workspace |
| `./agent_eva.sh server` | Start/reuse Alienware Ollama and start the control plane |
| `./agent_eva.sh hp-worker` | Start future HP worker connected to Alienware |
| `./agent_eva.sh alienware-worker` or `./start_alienware_worker.sh` | Start Alienware local worker against localhost |
| `./agent_eva.sh build` | Build server/worker wheels and compile Python sources |
| `./agent_eva.sh test` | Run server and worker tests |
| `./agent_eva.sh health` | Check local server health |
| `./agent_eva.sh token` | Print token for manual/QR transfer; keep private |

Run the Alienware server and each worker in separate terminal windows. Stop a process with `Ctrl+C`. The server launcher owns the Ollama process only when it had to start it; an already-running system Ollama service is left untouched.

## 6. M1.2 capability-aware worker management

Workers report a versioned capability snapshot at registration and refresh it during heartbeat:

- OS, release, machine architecture, Python version, CPU model/count and normalized load estimate.
- Total and available physical memory.
- Total/free disk space on the first configured workspace volume.
- NVIDIA detection and GPU model/memory when `nvidia-smi` is available.
- Availability of common development tools such as Git, CMake, Ninja, GCC/G++, Clang, Python, pytest and Node.

Projects retain the original primary worker/workspace fields. To make the same project available on multiple workers, register a mapping from worker IDs to absolute workspace paths in the optional `worker_workspaces` JSON field. Every mapped worker must already be registered. The path must resolve under that worker's configured workspace roots when a task is executed; the worker's configured root itself must exist.

Tasks support two assignment modes:

- **Manual:** assigned to the project's primary worker (or an explicitly supplied worker ID with a registered project workspace).
- **Automatic:** any online worker that has a workspace mapping for the project and satisfies the requested minimum available RAM, required tools and NVIDIA requirement may claim the task. The worker-pull protocol and SQLite atomic claim ensure that only one worker claims a given task.

An automatic task remains queued if no online worker satisfies its requirements. It is not silently sent to an unsuitable worker.

The dashboard shows CPU, RAM, disk and GPU summaries, and exposes assignment/resource requirement controls. M1.2 still supports only the harmless `ping` task; resource requirements validate worker eligibility, not actual workload performance.

## 7. Strict AI-agent execution policy

This is a mandatory architecture constraint for future AI-agent roles and orchestration:

- Exactly one AI agent may be active globally across Agent_Eva.
- Manager, Developer, Tester and future roles must run sequentially, never in parallel.
- Inactive agents remain suspended and must not run inference, background loops or polling.
- Handoff must checkpoint state and release a centrally coordinated global execution permit before another agent starts.
- Multiple worker daemons may maintain low-cost heartbeats and report capabilities; that does not authorize concurrent AI-agent execution.

M1.2 does not yet introduce AI agent roles or model inference. See `docs/AGENT_EXECUTION_POLICY.md`.

## 8. M1.3 project and workspace management

- Projects can be created, inspected, renamed, reassigned to a registered primary worker, archived and restored.
- A project can have a distinct absolute workspace path on each registered worker. Mappings can be added or removed; the primary worker mapping cannot be removed until the primary worker is changed.
- Workspace validation is worker-confirmed. The server sends each worker its mapped project paths during heartbeat; the worker verifies that each path is inside its configured workspace roots, exists as a directory and is readable/writable. Results return on the next heartbeat.
- Validation is advisory and time-sensitive. A path can become unavailable after validation; task execution still performs its own workspace-root guard.
- A project with task history cannot be hard-deleted. Archive it instead, preserving task history. Archived projects cannot receive new tasks or workspace changes until restored.
- Project database changes use additive migrations; existing M0/M1 projects and tasks are retained.

The dashboard provides project details, archive/restore, worker mapping, path-validation requests and guarded delete actions.

## 9. M1.2 limitations

- Only `ping` tasks are supported.
- Automatic assignment is pull-based: eligible workers compete to claim queued work; it is not a predictive performance optimizer.
- CPU load is a lightweight normalized load estimate where the OS exposes it; it is not a cross-platform benchmark.
- NVIDIA details depend on `nvidia-smi`; GPU utilization telemetry is not yet collected.
- Running-task cancellation is not offered because the worker protocol has no cooperative cancellation channel.
- No arbitrary command execution, source-file modification, build/test runner or AI inference.
- Global AI-agent execution permit enforcement will be implemented with the future AI-agent runtime; the single-active-agent rule is already frozen as mandatory architecture policy.
- Shared bearer-token authentication remains a trusted-LAN prototype. Do not expose the service publicly.

## 9. Run automated tests

From the repository root on Alienware Ubuntu:

```bash
./agent_eva.sh test
```

Or run a single suite:

```bash
(cd server && .venv/bin/python -m pytest -v)
(cd worker && .venv/bin/python -m pytest -v)
```

## 8. M1.3 project and workspace management

- Projects can be created, inspected, renamed, reassigned to a registered primary worker, archived and restored.
- A project can have a distinct absolute workspace path on each registered worker. Mappings can be added or removed; the primary worker mapping cannot be removed until the primary worker is changed.
- Workspace validation is worker-confirmed. The server sends each worker its mapped project paths during heartbeat; the worker verifies that each path is inside its configured workspace roots, exists as a directory and is readable/writable. Results return on the next heartbeat.
- Validation is advisory and time-sensitive. A path can become unavailable after validation; task execution still performs its own workspace-root guard.
- A project with task history cannot be hard-deleted. Archive it instead, preserving task history. Archived projects cannot receive new tasks or workspace changes until restored.
- Project database changes use additive migrations; existing M0/M1 projects and tasks are retained.

The dashboard provides project details, archive/restore, worker mapping, path-validation requests and guarded delete actions.

## 9. M1.2 limitations

- Only `ping` tasks are supported.
- Running-task cancellation is not offered because the current worker protocol has no cooperative cancellation channel.
- No arbitrary command execution, source-file modification, build/test runner or AI inference.
- Shared bearer-token authentication is still a trusted-LAN prototype. TLS, per-worker credentials, token rotation and production-grade sandboxing remain future work.


## 10. M2 VS Code extension

The independent extension lives in `vscode-extension/`. It uses the existing HP REST API and stores the shared token in VS Code Secret Storage. On Alienware, configure the HP private-LAN URL (for example `http://192.168.1.12:8765`), then open a folder mapped to the Alienware local worker. The extension detects the project from its registered workspace mapping, displays workers and recent tasks, and can queue the existing harmless ping task after confirmation. It can browse local workspace files, but it does not upload or modify source files.

See [`vscode-extension/README.md`](vscode-extension/README.md) for installation and setup. M2 does not enable AI inference, arbitrary commands, builds, tests or source modification.


## 11. M3 local AI runtime

M3 adds an optional local inference adapter for an Ollama-compatible runtime. It does not add a cloud provider or silently fall back to a hosted model.

Configure the server environment before starting the Alienware control plane:

```bash
export AGENT_EVA_OLLAMA_URL="http://127.0.0.1:11434"
export AGENT_EVA_MODEL="your-installed-model"
./agent_eva.sh server
```

The runtime is hosted only on Alienware; HP is a future worker and must not host inference. Do not expose the model runtime or Agent_Eva server to the public internet.

Authenticated endpoints:
- `GET /api/v1/ai/runtime/status` — runtime reachability, installed models and global execution policy.
- `POST /api/v1/ai/generate` — one bounded prompt request to an installed local model.

The database contains one global inference lease shared by all callers. Concurrent inference requests are rejected with HTTP 409 while the permit is held. Expired leases can be recovered after a server crash. This is the sequential inference foundation; it does not yet create Manager/Developer/Tester agents or autonomous coding workflows.

M3 deliberately does not enable source modification, arbitrary command execution, build/test execution, tool calling, RAG or multi-agent orchestration. Model installation and hardware benchmarking are deployment steps and must be validated on Alienware.


## 12. M4.3 controlled AI code proposals

1. Submit an engineering task and approve it using the M4.2 workflow.
2. In Recent tasks, select **Generate code proposal** on the approved task. The Alienware server uses the configured local Ollama model and the existing global single-inference lease.
3. Review the proposal in the **AI-generated code proposals** panel. Generation does not write to the workspace.
4. Select **Approve & apply** only after reviewing the generated paths and content. The assigned worker creates new files on its next polling cycle.
5. Use **Review** to inspect generated contents and the status to confirm application.

M4.3 currently supports new-file creation only (maximum 8 files, 128 KiB per file and 512 KiB total). Existing files are never overwritten. No command, build, test or deployment is run. Existing-file edits and hash-guarded patching are explicitly deferred. See `docs/M4_3_ACCEPTANCE.md`.


## M4.4 — Controlled C++ build and execution

M4.4 allows a separately approved build/run request for a C++ source file created by an applied M4.3 proposal. It does not enable arbitrary shell commands or user-defined build flags.

- Create a build/run request from an applied proposal in the dashboard.
- Review and explicitly approve the separate request.
- The assigned worker verifies the approved source hash and workspace boundary.
- The worker uses fixed C++17 compiler flags and a temporary build output; compilation and execution both run inside bubblewrap.
- Runtime execution requires Linux `bubblewrap`; it fails closed if the sandbox is unavailable.
- Results include build/run exit codes, bounded stdout/stderr and status.

Install bubblewrap on the Alienware worker before testing execution:

```bash
sudo apt update
sudo apt install bubblewrap
```

The Alienware worker launcher defaults to `http://127.0.0.1:8765`. The future HP worker launcher prompts for the Alienware server LAN address unless `AGENT_EVA_SERVER_URL` is set.


## M4.5 — Controlled Testing Framework

M4.5 adds separately approved, fixed-policy C++ unit/integration test execution for test translation units included in an applied code proposal. See `docs/M4_5_ACCEPTANCE.md` for workflow, constraints, and acceptance criteria.

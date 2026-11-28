# Agent_Eva M0 — Distributed Foundation

**Status:** M0 starter package for the approved Agent_Eva architecture baseline v1.0  
**Control plane:** HP laptop running Ubuntu  
**Workers:** HP Ubuntu local worker + Alienware worker (Ubuntu or Windows 11)  
**Dashboard client:** iPad or any browser on the trusted private LAN

M0 establishes the distributed foundation: a FastAPI control plane, a responsive status/landing page, SQLite persistence, authenticated worker registration and heartbeats, project registration, a task queue, worker reconnect handling, expiring task leases, and a harmless `ping` task.

> **M0 safety boundary:** workers can execute only the built-in `ping` task. There is no arbitrary shell execution, source editing, build execution, test execution, or unrestricted command runner in this milestone. The workspace path check is a guardrail, not a security sandbox.

## 1. Network layout

Connect HP, Alienware and iPad to the same trusted private Wi-Fi/LAN. On HP Ubuntu, find its LAN address:

```bash
hostname -I
```

Use the actual HP address for Alienware and iPad. Do not expose port `8765` to the public internet and do not configure router port forwarding.

## 2. HP Ubuntu — one-time setup

Install Python and OpenSSL if needed:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip openssl
```

Extract the package and enter its server folder:

```bash
cd Agent_Eva_M0/server
chmod +x setup.sh run.sh
./setup.sh
```

Create a private configuration directory and generate a strong shared token. This token is a credential: do not commit it, paste it into screenshots, or send it in chat.

```bash
mkdir -p "$HOME/.config/agent_eva"
chmod 700 "$HOME/.config/agent_eva"
openssl rand -hex 32 > "$HOME/.config/agent_eva/shared_token"
chmod 600 "$HOME/.config/agent_eva/shared_token"
```

### Start the server (Terminal 1 on HP)

```bash
cd Agent_Eva_M0/server
export AGENT_EVA_SHARED_TOKEN="$(cat "$HOME/.config/agent_eva/shared_token")"
export AGENT_EVA_HOST='0.0.0.0'
export AGENT_EVA_PORT='8765'
./run.sh
```

Keep this terminal open. Check locally from another HP terminal:

```bash
curl http://127.0.0.1:8765/health
```

The server binds to the LAN because the iPad and Alienware need to reach it. Restrict inbound port `8765` to trusted device IPs using your firewall/router rules. If UFW is already active, for example:

```bash
sudo ufw status
sudo ufw allow from ALIENWARE_LAN_IP to any port 8765 proto tcp
sudo ufw allow from IPAD_LAN_IP to any port 8765 proto tcp
```

Replace the example placeholders with the actual private IP addresses. Do not enable UFW remotely without checking existing SSH/network rules first. Do not create a broad public firewall rule.

## 3. HP Ubuntu — install and start the local worker

Create a dedicated workspace and install the worker:

```bash
mkdir -p "$HOME/AgentEvaWorkspaces/demo"
cd Agent_Eva_M0/worker
chmod +x setup.sh run.sh
./setup.sh
```

### Start the HP worker (Terminal 2 on HP)

```bash
cd Agent_Eva_M0/worker
export AGENT_EVA_SERVER_URL='http://127.0.0.1:8765'
export AGENT_EVA_SHARED_TOKEN="$(cat "$HOME/.config/agent_eva/shared_token")"
export AGENT_EVA_WORKER_ID='hp-local'
export AGENT_EVA_WORKER_NAME='HP Ubuntu Local Worker'
export AGENT_EVA_WORKSPACE_ROOTS="$HOME/AgentEvaWorkspaces"
./run.sh
```

The HP server and HP worker are separate processes. Stopping or restarting the worker should not stop the server.

## 4. Register an HP demo project and verify a task

Run these commands in another HP terminal, using the same token file:

```bash
export AGENT_EVA_SHARED_TOKEN="$(cat "$HOME/.config/agent_eva/shared_token")"
curl -X POST http://127.0.0.1:8765/api/v1/projects \
  -H "Authorization: Bearer $AGENT_EVA_SHARED_TOKEN" \
  -H 'Content-Type: application/json' \
  -d "{\"project_id\":\"hp-demo\",\"name\":\"HP Demo\",\"worker_id\":\"hp-local\",\"workspace\":\"$HOME/AgentEvaWorkspaces/demo\"}"
```

Queue a harmless ping task:

```bash
curl -X POST http://127.0.0.1:8765/api/v1/tasks \
  -H "Authorization: Bearer $AGENT_EVA_SHARED_TOKEN" \
  -H 'Content-Type: application/json' \
  -d '{"project_id":"hp-demo","task_type":"ping"}'
```

Check the task result:

```bash
curl http://127.0.0.1:8765/api/v1/tasks \
  -H "Authorization: Bearer $AGENT_EVA_SHARED_TOKEN"
```

Expected result: the task reaches `completed`, and its result contains `"message":"pong"` and `"workspace_validated":true`.

## 5. Alienware worker — Ubuntu boot

Install Python tooling on Alienware Ubuntu:

```bash
sudo apt update
sudo apt install -y python3 python3-venv python3-pip
mkdir -p "$HOME/AgentEvaWorkspaces/demo"
```

Extract the same package on Alienware, then install:

```bash
cd Agent_Eva_M0/worker
chmod +x setup.sh run.sh
./setup.sh
```

Transfer the shared token to Alienware using a trusted method (for example, a temporary encrypted transfer or password manager). Do not put it in source control or screenshots. Store it in a private file on Alienware with permissions `600`, then start the worker:

```bash
mkdir -p "$HOME/.config/agent_eva"
chmod 700 "$HOME/.config/agent_eva"
# Place the HP-generated token in ~/.config/agent_eva/shared_token securely.
chmod 600 "$HOME/.config/agent_eva/shared_token"

cd Agent_Eva_M0/worker
export AGENT_EVA_SERVER_URL='http://HP_LAN_IP:8765'
export AGENT_EVA_SHARED_TOKEN="$(cat "$HOME/.config/agent_eva/shared_token")"
export AGENT_EVA_WORKER_ID='alienware-ubuntu'
export AGENT_EVA_WORKER_NAME='Alienware Ubuntu Worker'
export AGENT_EVA_WORKSPACE_ROOTS="$HOME/AgentEvaWorkspaces"
./run.sh
```

Replace `HP_LAN_IP` with the actual HP private LAN address. The worker initiates the connection to HP; HP does not SSH into Alienware.

## 6. Alienware worker — Windows 11 boot

Install Python 3.10+ and ensure the Python launcher (`py`) is available. Create `C:\AgentEvaWorkspaces\demo`. Extract the package and open PowerShell:

```powershell
cd .\Agent_Eva_M0\worker
Set-ExecutionPolicy -Scope Process Bypass
.\setup.ps1
```

Store the same HP-generated token in a protected local file or approved secret manager. Set the worker configuration and run:

```powershell
$env:AGENT_EVA_SERVER_URL = "http://HP_LAN_IP:8765"
$env:AGENT_EVA_SHARED_TOKEN = "SAME_TOKEN_AS_HP"
$env:AGENT_EVA_WORKER_ID = "alienware-windows"
$env:AGENT_EVA_WORKER_NAME = "Alienware Windows Worker"
$env:AGENT_EVA_WORKSPACE_ROOTS = "C:\AgentEvaWorkspaces"
.\run.ps1
```

Replace `HP_LAN_IP` and `SAME_TOKEN_AS_HP` with your actual values. Avoid saving the token in scripts or a Git repository. Worker IDs should be unique: use `alienware-ubuntu` and `alienware-windows` for the two different OS boots.

## 7. iPad and browser access

Open Safari on the iPad while it is connected to the same trusted Wi-Fi:

```text
http://HP_LAN_IP:8765/
```

The root page is the M0 status/landing page. It is not yet the full interactive dashboard; the functional dashboard is a later milestone. API documentation is available at:

```text
http://HP_LAN_IP:8765/docs
```

Private API endpoints require the bearer token. `/health` and the read-only landing page are intentionally unauthenticated for basic connectivity checks. Keep the server LAN-only.

## 8. Useful API endpoints

All endpoints below except `/health` and `/` require `Authorization: Bearer <token>`:

- `GET /health` — server health.
- `GET /` — M0 landing/status page.
- `POST /api/v1/workers/register` — worker registration (normally called by the worker process).
- `POST /api/v1/workers/{worker_id}/heartbeat` — worker heartbeat.
- `GET /api/v1/workers` — registered workers and reported host metadata.
- `POST /api/v1/projects` — register a project and assign it to a worker.
- `GET /api/v1/projects` — list projects.
- `POST /api/v1/tasks` — queue a supported task (`ping` only in M0).
- `GET /api/v1/tasks` — inspect task states and results.

## 9. Run automated tests

On Ubuntu, from the package root:

```bash
cd Agent_Eva_M0/server
./setup.sh
. .venv/bin/activate
python -m pytest -q

cd ../worker
./setup.sh
. .venv/bin/activate
python -m pytest -q
```

The Windows worker setup also provides `python -m pytest -q` inside its activated virtual environment.

## 10. M0 limitations and safety boundary

M0 supports only the built-in `ping` task. It does not execute shell commands, edit source files, compile code, run arbitrary tests or perform deployments. Workspace validation is a path-boundary check, not a sandbox. The shared-token authentication is suitable only as an initial trusted-LAN prototype; later milestones must add stronger per-worker identity, TLS, token rotation, approval policies and sandboxing.

The worker reports basic host metadata and installed tool availability for future scheduling, but M0 does not yet make capability-aware scheduling decisions. Task claims use expiring leases so a task can return to the queue after a worker disappears. This is a foundation for recovery, not a guarantee of exactly-once execution for future long-running tasks.

## 11. Next milestone

After M0 passes on the actual HP, Alienware and iPad environment, M1 will improve backend reliability, build the functional responsive dashboard, strengthen task lifecycle management, and expand audit/approval capabilities. AI inference is deliberately not part of M0; HP CPU and Alienware RTX 5060 GPU will be benchmarked before choosing a local model runtime.


## 10. Simplified worker launchers

The worker folder now includes convenience launchers:
- `start_worker.sh` for Linux. It uses the token file at `~/.config/agent_eva/shared_token`.
- `start_worker.ps1` for Windows PowerShell. It installs the Python environment on first run, asks for the HP shared token with hidden input, creates `C:\Users\<you>\Agent_Eva_Projects`, sets the worker configuration, and starts the worker.

### Windows 11 — one-script launch

1. Open PowerShell in the extracted `Agent_Eva_M0\worker` folder.
2. Run:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\start_worker.ps1
```

3. When prompted, paste the same shared token stored on HP at `~/.config/agent_eva/shared_token`. The prompt hides the token. Do not paste it into chat or screenshots.
4. Keep the PowerShell window open while the worker is running.

The Windows launcher currently targets the HP server address `192.168.1.12`. If the HP LAN address changes, edit the `AGENT_EVA_SERVER_URL` value near the top of `start_worker.ps1`.


## 12. M1.0 — Core Management Dashboard

M1.0 adds a browser-based management dashboard at `/`. Enter the existing shared token in the browser to view workers, projects, recent tasks and task counts. The token is held in `sessionStorage` for the current browser tab session; use **Lock dashboard** to clear it. The dashboard refreshes every 10 seconds.

The dashboard can register projects against a selected worker and queue the existing safe `ping` task. It does not yet enable arbitrary command execution, code editing, builds, tests, AI agents or approvals. Worker online/offline display is derived from the last heartbeat (45-second freshness window); it does not change the worker's stored registration record.

The new authenticated `GET /api/v1/overview` endpoint provides the dashboard summary. Existing M0 API routes and SQLite tables are retained, so this update does not intentionally reset existing projects or task history. Back up the SQLite database before upgrading any live installation.

### Upgrade existing HP server

Stop the server with `Ctrl+C`, back up `server/agent_eva.db` (or the path configured by `AGENT_EVA_DB_PATH`), replace the server package with this M1.0 version, then run `./setup.sh` and `./run.sh` using the same `AGENT_EVA_SHARED_TOKEN`, host, port and database path as before. Keep the existing worker processes running if possible; restart them only if required.

### M1.0 validation

From the `server` directory, run `./setup.sh`, activate `.venv`, then run `python -m pytest -q`. The dashboard is served by the same FastAPI process and uses the existing authenticated API; it does not require a separate web server or cloud service.

# Agent_Eva — M1.1 Reliability Release

**Architecture:** local-first distributed engineering platform  
**Control plane:** HP Ubuntu laptop  
**Workers:** HP Ubuntu local worker and Alienware Windows/Ubuntu worker  
**Dashboard:** browser on HP, Alienware or iPad over the trusted private LAN

M1.1 builds on the working M1.0 control center. It adds bounded task-lease retries, task retry/cancel operations, task event history, and simpler setup/run/test commands.

> **Safety boundary remains unchanged:** workers execute only the built-in `ping` task. No arbitrary shell execution, source editing, build/test execution or deployment is enabled in this release. Workspace path validation is a guardrail, not a security sandbox.

## 1. HP Ubuntu — first-time setup

Extract the package, open a terminal in the `Agent_Eva` folder, then run:

```bash
chmod +x agent_eva.sh run_tests.sh check_health.sh start_server.sh start_hp_worker.sh
./agent_eva.sh setup
./agent_eva.sh init
```

`setup` creates the Python virtual environments and installs server/worker dependencies. `init` creates the shared token once at `~/.config/agent_eva/shared_token`; it will not overwrite an existing token. The token is a credential. Do not commit it or share screenshots containing it.

The server database is stored at `~/.local/share/agent_eva/agent_eva.db`, outside the source tree. When upgrading in-place, the launcher automatically copies the existing `server/agent_eva.db` to this location if the new database does not exist. If you extract into a separate new folder, copy your old database into the new data location before starting the server.

## 2. Start the HP server and local worker

Open **Terminal 1** in the `Agent_Eva` folder:

```bash
./agent_eva.sh server
```

The server listens on `0.0.0.0:8765` by default so trusted LAN devices can reach it. Keep the terminal open.

Open **Terminal 2** in the same folder:

```bash
./agent_eva.sh hp-worker
```

This starts the HP worker as a separate process. Its default workspace is `~/Agent_Eva_Projects` and its server URL is `http://127.0.0.1:8765`.

Optional: set `AGENT_EVA_HOST`, `AGENT_EVA_PORT`, `AGENT_EVA_DB_PATH`, `AGENT_EVA_WORKSPACE_ROOTS` or worker identity variables before launching if you need custom values.

## 3. Open the dashboard on iPad or another device

Find the HP LAN address:

```bash
hostname -I
```

Open Safari and visit `http://HP_LAN_IP:8765/`. Replace `HP_LAN_IP` with the actual private address. Keep all devices on the trusted home/office LAN. Do not configure public port forwarding.

To connect the dashboard, enter the shared token. On HP, display it as a QR code:

```bash
sudo apt install -y qrencode
qrencode -t ANSIUTF8 < "$HOME/.config/agent_eva/shared_token"
```

Scan with the iPad camera or a QR scanner that displays plain text, copy the token, and paste it into the dashboard. Treat the QR code exactly like a password. The dashboard keeps the token only in the current browser tab session.

Check server health from HP:

```bash
./agent_eva.sh health
```

## 4. Start Alienware Windows worker

Extract the same release on Alienware. Install Python 3.10+ and ensure the Python launcher `py` is available. Open PowerShell in the `Agent_Eva` folder:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\worker\setup.ps1
.\worker\start_worker.ps1
```

The launcher asks for the HP server LAN IP and the shared token (token input is hidden). It creates `C:\Users\<you>\Agent_Eva_Projects` and starts the Windows worker. It no longer embeds a fixed HP IP address in the script.

For Alienware Ubuntu, copy the package, place the same token in `~/.config/agent_eva/shared_token` with file permissions `600`, then run `./worker/start_worker.sh` after setting `AGENT_EVA_SERVER_URL` to `http://HP_LAN_IP:8765` and the worker ID/name/workspace roots as required.

## 5. One-command operations reference

Run these from the repository root on HP Ubuntu:

| Command | Purpose |
|---|---|
| `./agent_eva.sh setup` | Install/update both Python environments |
| `./agent_eva.sh init` | Create token if missing and prepare workspace |
| `./agent_eva.sh server` | Start control plane |
| `./agent_eva.sh hp-worker` | Start HP local worker |
| `./agent_eva.sh build` | Build server/worker wheels and compile Python sources |
| `./agent_eva.sh test` | Run server and worker tests |
| `./agent_eva.sh health` | Check local server health |
| `./agent_eva.sh token` | Print token for manual/QR transfer; keep private |

Run server and HP worker in separate terminal windows. Stop either with `Ctrl+C`.

## 6. M1.1 task management

The dashboard supports:

- Registering projects against registered workers.
- Queueing the safe `ping` task.
- Viewing task attempt counts and recent results.
- Cancelling tasks that are still queued.
- Retrying failed or cancelled tasks as a new linked task.
- Viewing a task's event timeline.

The API also supports bounded lease recovery. A task has a configurable `max_attempts` from 1 to 5 (default 2). If a worker disappears while holding a task, its lease expires; the scheduler requeues it while attempts remain, otherwise it marks the task failed. A worker-reported failure is not automatically retried; the user can explicitly retry it from the dashboard.

## 7. Run automated tests

From the repository root on HP Ubuntu:

```bash
./agent_eva.sh test
```

Or run a single suite:

```bash
(cd server && .venv/bin/python -m pytest -v)
(cd worker && .venv/bin/python -m pytest -v)
```

## 8. M1.1 limitations

- Only `ping` tasks are supported.
- Running-task cancellation is not offered because the current worker protocol has no cooperative cancellation channel.
- No arbitrary command execution, source-file modification, build/test runner or AI inference.
- Shared bearer-token authentication is still a trusted-LAN prototype. TLS, per-worker credentials, token rotation and production-grade sandboxing remain future work.

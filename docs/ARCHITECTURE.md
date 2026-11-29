# Agent_Eva architecture baseline — M1.1

## Node roles

- **HP Ubuntu:** FastAPI control plane, SQLite database, browser dashboard and a separately running local worker.
- **Alienware:** independently running worker on Windows 11 or Ubuntu; it initiates authenticated requests to the HP control plane.
- **iPad:** browser dashboard client over the trusted private LAN.
- **Future nodes:** may register as workers without changing the control-plane/worker communication model.

## Server components

- FastAPI REST API for health, worker registration/heartbeat, projects, tasks, task events and dashboard overview.
- SQLite persistence using WAL, foreign keys, busy timeout and additive schema migrations.
- Atomic task claiming with expiring leases.
- Bounded lease retry policy: per-task `attempt_count` and `max_attempts` (1–5, default 2).
- Task event history persisted in `task_events`.
- Dashboard served by the same backend API.

## Worker components

- Cross-platform Python worker.
- Worker-initiated authenticated registration, heartbeat and task polling.
- Host metadata collection (OS, CPU count/model, memory, Python, selected development tools and NVIDIA utility availability).
- Workspace-root path validation before executing the built-in ping task.

## Task lifecycle

`queued -> running -> completed | failed`

A worker lease expiry returns a task to `queued` while attempts remain; when the maximum attempt count is reached, the scheduler marks it failed. A dashboard retry creates a new queued task with `parent_task_id`. A queued task may be cancelled. Running cancellation is deliberately unavailable until the worker protocol supports cooperative cancellation.

## Security and safety boundary

- Shared bearer token is an initial trusted-LAN prototype credential.
- Workers initiate outbound requests; the server does not remote-shell into workers.
- Workspace validation is a guardrail, not a sandbox.
- Only the built-in `ping` task is supported. No arbitrary shell commands, source writes, builds, tests or deployments.
- Do not expose the server to the public internet or configure router port forwarding.

## Runtime operations

The repository-root `agent_eva.sh` is the Ubuntu command center for setup, token initialization, server start, HP worker start, tests and health checks. The Windows worker launcher prompts for the HP LAN IP and shared token at startup.

# Agent_Eva M0 architecture notes

## Roles

- **HP / Ubuntu:** FastAPI control plane, SQLite metadata and task queue, browser status page, plus a separately running local Python worker.
- **Alienware / Ubuntu or Windows 11:** portable Python worker with an OS-specific local workspace. The worker initiates authenticated requests to HP.
- **iPad:** browser client for the M0 landing page and API connectivity. The full interactive dashboard is planned for M1.

## Boundaries

- The server and worker are separate processes, including on HP.
- Worker IDs are explicit and unique per machine/OS instance.
- Projects are assigned to a worker and constrained to that worker's configured workspace roots.
- M0 supports only the harmless built-in `ping` task. No arbitrary shell, source writes, builds or tests are available.

## Communication and persistence

- Authenticated REST API with worker-initiated polling/heartbeat.
- SQLite stores workers, projects and task lifecycle state.
- Task claims are atomic and use expiring leases; stale claims can return to `queued` after the lease expires.
- Worker registration carries basic OS, CPU, memory and detected development-tool metadata. Scheduling does not yet use those capabilities.
- The shared bearer token is a prototype mechanism for a trusted private LAN only. Production-grade per-worker credentials and TLS remain future hardening work.

## Configuration

All environment variables use the `AGENT_EVA_` prefix. The server database defaults to `server/agent_eva.db` and can be relocated with `AGENT_EVA_DB_PATH`. The server bind address and port are `AGENT_EVA_HOST` and `AGENT_EVA_PORT`.

## Future milestones

M1 adds a functional dashboard and stronger task lifecycle/observability. Later milestones add capability-aware scheduling, sandboxed tool execution, code editing, build/test/debug agents, AI model routing and engineering memory.


## M1.0 dashboard increment

The control plane serves a responsive same-origin browser dashboard from `/`. The dashboard authenticates with the existing shared bearer token and calls `GET /api/v1/overview`, `POST /api/v1/projects`, and `POST /api/v1/tasks`. The token is stored only in browser `sessionStorage`; this is a trusted-LAN prototype, not a replacement for TLS, per-worker credentials or a hardened identity provider. Dashboard functionality is deliberately limited to visibility, project registration and the harmless ping task.

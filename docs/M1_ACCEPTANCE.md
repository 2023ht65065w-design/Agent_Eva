# Agent_Eva M1.0 Acceptance

## Included
- Responsive browser dashboard served by the existing FastAPI control plane.
- Session-scoped bearer-token entry and lock/logout action.
- Worker inventory with OS metadata and heartbeat-derived online/offline state.
- Project inventory and project registration against a selected worker.
- Task counters and recent task history.
- Safe ping-task submission from the dashboard.
- Authenticated overview API.
- Existing SQLite database and M0 routes retained.

## Not included yet
- Arbitrary shell execution or source-code changes.
- Build/test orchestration, AI inference, multi-agent planning.
- Per-worker credentials, TLS automation, approval policy engine.
- Advanced scheduling, cancellation, retries UI, audit/event timeline.

## Acceptance checks
1. `/health` returns `status=ok`.
2. `/` serves the Agent_Eva Control Center.
3. Dashboard rejects invalid tokens and loads with a valid token.
4. Registered workers appear with OS metadata and heartbeat freshness.
5. A project can be registered against an existing worker.
6. A ping task can be queued and its status/result appears after worker polling.
7. Existing M0 API and SQLite data remain available after upgrade.
8. `python -m pytest -q` passes.

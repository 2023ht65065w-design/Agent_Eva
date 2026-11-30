# M1.3 acceptance — Project & workspace management

## Implemented scope
- [x] Additive project lifecycle columns (`status`, `updated_at`, `archived_at`).
- [x] Project detail endpoint and project metadata update endpoint.
- [x] Primary worker reassignment while preserving the previous workspace mapping.
- [x] Archive and restore endpoints.
- [x] Guarded hard deletion; projects with task history cannot be deleted.
- [x] Add, update and remove per-worker workspace mappings.
- [x] Primary worker mapping cannot be removed.
- [x] Worker-confirmed workspace validation via heartbeat request/response.
- [x] Worker checks configured-root containment, directory existence and read/write access.
- [x] Archived projects reject new tasks and workspace modifications.
- [x] Dashboard project details, archive/restore, mapping, validation and delete controls.
- [x] Existing ping-only execution boundary retained.
- [x] Global sequential AI-agent policy remains unchanged and is not claimed as runtime-enforced.

## Safety and limitations
- Workspace validation is advisory and can become stale; the worker repeats root-boundary validation before task execution.
- No arbitrary commands, source modification, builds, tests or AI inference are enabled.
- Delete is intentionally unavailable after task history exists; archive is the supported lifecycle action.

## Automated tests
- Server API/migration suite and worker suite must pass.
- Live HP server + Alienware Windows worker integration remains required before milestone acceptance.

## Development-container verification (2026-11-29)
- Server tests: 22 passed.
- Worker tests: 9 passed.
- Dashboard JavaScript syntax: passed (`node --check`).
- Python wheel builds: server 0.6.0 and worker 0.4.0 passed with locally installed build dependencies.
- Live HP/Alienware deployment and migration against the user's production database: pending.

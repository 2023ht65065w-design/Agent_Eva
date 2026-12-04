# M1.2 acceptance — Distributed worker management

## Implemented scope
- [x] Versioned worker capability metadata.
- [x] CPU model/count/load snapshot.
- [x] Total and available RAM reporting.
- [x] Workspace-volume total/free disk reporting.
- [x] NVIDIA GPU detection and basic device/memory information where `nvidia-smi` is available.
- [x] Development-tool discovery.
- [x] Capability refresh on worker heartbeat.
- [x] Additive SQLite migrations preserving M0/M1 data.
- [x] Per-worker project workspace mapping.
- [x] Manual project-worker task assignment.
- [x] Automatic pull assignment to an online worker meeting RAM/tool/GPU requirements.
- [x] Ineligible workers leave automatic tasks queued.
- [x] Dashboard resource visibility and task requirement controls.
- [x] Existing safe `ping`-only execution boundary preserved.
- [x] Strict global sequential AI-agent policy documented for future agent runtime.

## Explicitly not implemented
- AI Manager/Developer/Tester agents or model inference.
- Global AI-agent execution permit implementation (no AI agents exist yet).
- Arbitrary shell execution, source modification, builds or tests on remote workers.
- Full GPU utilization telemetry or cross-platform performance benchmarking.

## Acceptance tests
- Server API and migration tests.
- Worker capability collection and heartbeat tests.
- Automatic capability eligibility and workspace-routing tests.
- Manual assignment isolation tests.
- Full M1.1 regression suite.
- Real HP/Alienware integration and Windows/Ubuntu resource telemetry still require deployment validation by the user.


## Local build validation (2026-11-29)
- Server automated tests: 17 passed.
- Worker automated tests: 8 passed.
- Python compile checks: passed for server and worker packages.
- Dashboard JavaScript syntax check: passed.
- Server wheel: `agent_eva_server-0.5.0-py3-none-any.whl` built successfully.
- Worker wheel: `agent_eva_worker-0.3.0-py3-none-any.whl` built successfully.
- HP/Alienware deployment validation: pending; this package was built and tested in the development container, not on the user's live HP/Windows machines.

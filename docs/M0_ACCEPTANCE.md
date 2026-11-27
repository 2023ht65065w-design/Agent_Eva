# Agent_Eva M0 acceptance checklist

This checklist separates automated checks executed in the package build environment from deployment checks that must still be run on the user's actual machines.

## M0 functional acceptance

- [x] HP control-plane process and worker process are configured separately.
- [x] A worker can register with a unique ID and report OS/CPU/memory/tool metadata.
- [x] HP local worker can use `127.0.0.1` to reach the HP control plane.
- [x] Alienware worker can use the HP private LAN address (Ubuntu and Windows scripts are included).
- [x] Server persists worker, project and task records in SQLite.
- [x] Worker health heartbeats are supported.
- [x] Project records are assigned to a specific worker.
- [x] Only the built-in `ping` task is accepted in M0.
- [x] Workspace roots are validated before a ping task is completed.
- [x] Private worker/project/task API endpoints require the shared bearer token.
- [x] Task claims are atomic, worker-bound and have an expiry lease.
- [x] Earlier prototype SQLite schemas can be migrated without dropping existing records.
- [x] The M0 landing page and health endpoint are available.

## Automated checks executed in this build environment

| Check | Result |
|---|---|
| Server API tests | 8 passed |
| Worker tests | 6 passed |
| Python compile check | Passed |
| Bash syntax checks | Passed |
| Project naming consistency scan | No matches |

The automated checks were run in the package build container using Python 3.13.5 and pytest 9.0.2. They do not prove that the package has been installed or executed on the user's HP, Alienware or iPad.

## Deployment checks still required

- [ ] Install and start the server on HP Ubuntu.
- [ ] Start the HP local worker and confirm `hp-local` appears in `GET /api/v1/workers`.
- [ ] Register an HP project and complete a ping task.
- [ ] Start the Alienware Ubuntu worker and complete a ping task.
- [ ] Start the Alienware Windows worker in a separate Windows boot and complete a ping task.
- [ ] Open the M0 landing page from iPad Safari over the trusted LAN.
- [ ] Confirm firewall rules restrict port 8765 to trusted devices.
- [ ] Restart the server and verify persisted project/task history remains available.
- [ ] Stop a worker during a claimed task and verify that the task is re-queued after its lease expires.

## Explicit limitations

M0 is not yet the full dashboard and does not provide arbitrary source-code editing, shell execution, builds, tests, multi-agent planning, local model inference, per-worker credentials, production TLS, or a complete OS-level sandbox. These are later milestone deliverables. The shared token and workspace path validation are prototype controls for a trusted private LAN, not production-grade isolation.

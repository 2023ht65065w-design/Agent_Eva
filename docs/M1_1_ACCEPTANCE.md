# Agent_Eva M1.1 Acceptance

## Included
- Bounded task lease recovery using per-task attempt counters and maximum attempts.
- Lease-expired tasks are requeued while attempts remain and fail after the retry limit.
- Task event timeline records queue, claim, lease recovery, completion, failure, retry and cancellation events.
- Explicit retry creates a new task linked to its parent task.
- Queued-task cancellation; running-task cancellation is intentionally not exposed.
- Dashboard shows attempt counts and task actions/events.
- Worker online/offline state is derived from heartbeat freshness.
- Root Ubuntu command launcher for setup, token initialization, server, HP worker, tests and health check.
- Windows worker launcher prompts for the HP IP and shared token rather than using a hard-coded IP.
- SQLite runtime database defaults to the user's data directory, outside the source tree.
- Existing M0/M1.0 API shape and SQLite data are retained through additive migrations.

## Safety boundary
Only the built-in `ping` task is executable. No arbitrary shell execution, source editing, build/test execution or deployment is enabled.

## Acceptance checks
1. Existing M1.0 SQLite database opens and migrates without losing worker/project/task rows.
2. `/health` returns `status=ok` and reports version `0.4.0`.
3. Dashboard connects with a valid token and rejects an invalid token.
4. Workers can register, heartbeat, claim and complete ping tasks.
5. A lease expiry requeues a task while attempts remain.
6. A lease expiry marks a task failed after its configured maximum attempts.
7. Failed/cancelled tasks can be explicitly retried into a new linked task.
8. Only queued tasks can be cancelled.
9. Task event timeline reports the expected ordered events.
10. `./agent_eva.sh test` runs both server and worker test suites.
11. Root setup/run/health scripts pass shell syntax checks.
12. Windows worker launcher asks for server IP and token without embedding a fixed IP.

## Not included yet
- Cooperative cancellation of running tasks.
- Per-worker credentials, TLS automation or approval policy engine.
- Arbitrary source operations, build/test orchestration or AI inference.
- Resource-aware automatic scheduling.

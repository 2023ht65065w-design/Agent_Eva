# M4.2 Acceptance — Engineering Task Lifecycle & Approval

## Scope

M4.2 adds an approval-gated engineering-task proposal workflow to the existing Agent_Eva control plane and dashboard. It does not add source editing, shell execution, build/test execution, or worker-side engineering execution.

## Workflow

- Dashboard submits an engineering proposal with project, title, description, requirements, and acceptance criteria.
- New engineering tasks enter `pending_approval` and are recorded in the existing task/event store.
- An authenticated dashboard action can approve or reject a pending proposal.
- Approval changes the proposal state to `approved`, records the actor/time/comment, and appends an audit event.
- Rejection changes the state to `rejected`, records the comment and completion time, and appends an audit event.
- Approval explicitly does **not** enqueue or dispatch the task. Engineering tasks are not eligible for the existing worker polling endpoint.
- Existing `ping` task creation, worker scheduling, retry, lease, and result paths remain unchanged.

## API

- `POST /api/v1/engineering-tasks`
- `POST /api/v1/engineering-tasks/{task_id}/approve`
- `POST /api/v1/engineering-tasks/{task_id}/reject`

All endpoints require the existing bearer-token authentication. Payloads are bounded and validated by Pydantic. Tasks require an active project.

## Persistence

Additive SQLite migration adds title, description, acceptance criteria, approval actor/time/comment columns to `tasks`. Existing task rows and task event history are preserved. The existing `task_events` table stores submission and decision events.

## Safety / architecture invariants

- HP Ubuntu remains the central control plane, database, dashboard, and local AI runtime.
- Alienware remains a worker; iPad remains a browser dashboard client.
- Worker-initiated authenticated polling is unchanged.
- Existing worker execution remains limited to the built-in harmless `ping` task.
- No arbitrary shell, filesystem writes, source modification, builds, tests, deployment, or remote-control endpoint is introduced.
- Approval is a governance decision only; `approved` is not a worker-claimable status.
- The global single-inference lease and local-only Ollama policy are unchanged.

## Automated validation

M4.2 tests cover authentication, project validation, required content, proposal persistence, approval/rejection transitions, duplicate decision rejection, audit events, archived-project rejection, worker non-claimability, and dashboard workflow presence. The full API test suite is run before packaging.

## Manual validation still required

- Open the dashboard in Firefox and iPad Safari.
- Submit an engineering task and verify it appears as `pending_approval`.
- Approve one proposal and reject another; verify audit history and status.
- Confirm no engineering proposal is ever returned by worker polling, including after approval.

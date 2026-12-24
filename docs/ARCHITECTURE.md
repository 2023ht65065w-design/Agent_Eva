# Agent_Eva architecture baseline — M4.4

## Node roles

- **Alienware Ubuntu:** sole FastAPI control plane, SQLite database, browser dashboard, local Ollama inference runtime, global inference lock, and local development worker.
- **HP Ubuntu:** currently inactive; after development it will join as an additional worker that initiates authenticated requests to Alienware.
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
- M4.3 source creation is limited to approved new files. M4.4 adds only the fixed-policy C++17 build/run flow described below; arbitrary shell commands, arbitrary arguments, scripts and deployments remain prohibited.
- Do not expose the server to the public internet or configure router port forwarding.

## Runtime operations

The repository-root `agent_eva.sh` is the Ubuntu command center. Alienware runs the server and local worker using localhost; the future HP worker connects to Alienware over the trusted LAN.


## M1.2 worker capability and scheduling extensions

- Workers report versioned capabilities and lightweight resource snapshots during registration and heartbeat: CPU count/model/load, total and available RAM, workspace-volume disk capacity, GPU detection/details, OS and available development tools.
- Project workspaces may be registered per worker using `worker_workspaces`; the original primary `worker_id` and `workspace` fields remain supported for backward compatibility.
- Tasks support manual assignment to a project worker or automatic pull-based assignment to an online, eligible worker with a registered workspace for that project.
- Automatic assignment evaluates minimum available RAM, required tools and NVIDIA availability. Workers that do not satisfy the requirements leave the task queued.
- Worker-initiated polling and authenticated communication remain unchanged. No server-initiated remote execution is introduced.
- M1.2 continues to execute only the built-in `ping` task.

## Strict AI-agent execution policy (architecture constraint)

This is a mandatory constraint for every future AI-agent runtime, orchestration service and agent handoff implementation:

- `MAX_ACTIVE_AI_AGENTS = 1` globally across the entire Agent_Eva platform.
- AI agents (including Manager, Developer and Tester roles) execute sequentially; parallel agent execution is prohibited.
- At any moment, at most one AI agent may perform inference, tool use or task execution.
- Inactive agents must be suspended/idle and must not run background loops, inference, polling or other resource-consuming work.
- Agent handoff must release the global execution permit before another agent acquires it.
- The global permit must be coordinated centrally and persisted/leased safely so multiple worker machines cannot independently activate agents.
- Agent state and handoff context must be persisted so a suspended agent can resume without remaining active in memory.
- This policy governs AI-agent concurrency, not the number of registered worker machines. Multiple worker processes may remain connected for heartbeat and capability reporting; this does not authorize parallel AI-agent execution.

M1.2 does not introduce AI agent roles or inference. The strict policy is recorded now so later milestones cannot implement parallel Manager/Developer/Tester agents by accident.


## M1.3 project and workspace lifecycle

- Projects have `active` or `archived` status, update timestamps and archive timestamps.
- Project name, primary worker and primary workspace are editable. Project IDs remain stable.
- Worker-specific workspace mappings are managed independently while retaining the primary mapping invariant.
- Worker heartbeat responses carry the mapped project paths that worker should validate. The worker confirms root containment, directory existence and read/write access; the result is returned in its next heartbeat metadata.
- Validation results are observations, not guarantees. The worker rechecks the workspace boundary immediately before a task.
- Hard deletion is blocked when task history exists. Archiving preserves all related task and event records.
- Schema changes are additive and preserve existing project/task records.


## M2 independent VS Code extension

- The VS Code extension is an independent client of the existing FastAPI control plane; it does not host or replace server/worker responsibilities.
- It authenticates using the existing shared bearer token, stored in VS Code Secret Storage, and reads the existing project, worker and task APIs.
- It identifies the current project by matching the opened workspace path against `worker_workspaces`; a manual project selection is available when path matching is unavailable.
- Workspace file browsing is local to VS Code. File contents are not uploaded to the server.
- The only task submission exposed in M2 is the existing explicitly confirmed built-in `ping` task.
- No source writes, arbitrary commands, build/test execution, deployment or model inference are enabled.
- The extension is a presentation/control client; workers still initiate all worker communications and the Alienware server remains the control plane.
- The strict global single-active-AI-agent policy remains mandatory for future agent runtime implementation; M2 does not introduce AI agents or inference.


## M3 local AI runtime extension

- The Alienware FastAPI control plane exposes an authenticated adapter to an Ollama-compatible local/private-LAN inference runtime.
- Runtime selection is configured by `AGENT_EVA_OLLAMA_URL` and `AGENT_EVA_MODEL`; no cloud provider or cloud fallback is present.
- Runtime status reports endpoint reachability and installed model names. The dashboard displays availability and the execution policy.
- All inference requests acquire one SQLite-coordinated global execution lease. The singleton lease is platform-wide, not per worker. Concurrent inference is rejected; expired leases can be reclaimed after a crash.
- The M3 adapter accepts prompt/system text only. It does not provide tools, filesystem access, shell execution, source editing or agent orchestration.
- AI inference is hosted only on Alienware. HP is reserved as an additional worker and does not host the control plane or inference runtime.


## M4.2 engineering task lifecycle and approval

- Engineering proposals are stored in the existing task/task-event model with title, description, requirements, and acceptance criteria.
- Engineering proposals move through `pending_approval` to `approved` or `rejected`; decisions are authenticated and audited.
- `approved` is a governance state only. It is not eligible for worker polling and is not converted to `queued` in M4.2.
- The worker protocol continues to execute only the built-in `ping` task. Source editing, shell commands, builds, tests, and deployments remain out of scope until later explicitly reviewed milestones.


## M4.3 controlled AI code proposals

- Only M4.2-approved engineering tasks can request code generation. The Alienware control plane sends bounded task context to the configured local Ollama model under the existing global SQLite inference lease.
- The model has no tools or filesystem access. It returns a strict JSON proposal; the server validates and persists it without writing to a project workspace.
- A separate dashboard review and approval is required before applying generated changes.
- Approved changes are delivered through a worker-initiated authenticated poll. The worker can create new text files only beneath its configured workspace roots; existing files are never overwritten.
- Generated paths, file count and payload size are bounded. Symlink traversal and parent-directory escapes are rejected.
- M4.3 does not add shell execution, build/test execution, deployment, existing-file modification or cloud inference. Alienware is the control plane and sole inference host; HP is reserved as a future additional worker. The one-global-inference policy remains unchanged.


## M4.4 controlled C++ build and sandboxed execution

- Only a successfully applied M4.3 change set can create an execution request.
- Creating a request does not execute anything. A separate authenticated dashboard approval is required.
- The server binds the request to the assigned worker, the mapped workspace, one C++ source path already present in the approved change set, and the SHA-256 of the approved proposal content.
- Worker polling is worker-initiated and authenticated. Requests are leased to the assigned online worker; results are accepted only from the worker holding the lease.
- The worker revalidates workspace containment, rejects symlinked or missing sources, and verifies the source SHA-256 before building.
- Build policy is fixed: `g++ -std=c++17 -Wall -Wextra -Wpedantic -O2`; no user-supplied compiler flags, shell, build scripts, CMake, Make, or arbitrary command execution.
- The compiler itself runs inside bubblewrap with network disabled, a read-only host filesystem and only its temporary output directory writable. Build output is written outside the project workspace. Build timeout is 60 seconds.
- Execution is Linux-only and fail-closed: `bubblewrap` is mandatory. The program runs with network namespace isolation, a read-only host filesystem, a private `/tmp`, no stdin, no user-provided arguments, and a 10-second timeout. If bubblewrap is missing or cannot establish the sandbox, execution fails without falling back to unsandboxed execution.
- Stdout/stderr are bounded to 32 KiB each. The dashboard displays the request state and captured build/run result.
- The execution API and database do not provide arbitrary shell/command fields. Only the fixed C++ build/run operation is supported.
- M4.4 is not a general-purpose security sandbox or deployment system. Bubblewrap reduces filesystem/network access, but does not replace OS-level isolation, resource quotas, or a dedicated unprivileged execution account. Treat generated code as untrusted.
- All execution decisions, worker claims and results are recorded as task audit events.
- Alienware remains the only AI inference host. HP is a future worker only. Global inference concurrency remains exactly one.

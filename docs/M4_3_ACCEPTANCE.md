# M4.3 Acceptance — Controlled AI Code Proposals

## Scope

M4.3 adds local-model generation of bounded code-file proposals for M4.2-approved engineering tasks, dashboard review, a second explicit approval, and worker-side creation of new files inside the registered project workspace.

## Workflow

1. Submit and approve an engineering task using the existing M4.2 workflow.
2. An authenticated dashboard user requests code generation.
3. The HP control plane sends the task context to the configured local Ollama model while holding the existing global SQLite inference lease.
4. The model must return strict JSON containing a summary and complete file contents. The server validates paths, file count, per-file size, total size and duplicate paths, then stores the proposal. Generation never writes to a project workspace.
5. The dashboard displays proposal metadata and a bounded source preview.
6. A separate explicit approval moves the proposal to `approved_for_apply`; rejection is terminal.
7. The assigned worker claims the approved proposal through an authenticated worker-initiated poll and creates new files only under its configured workspace root.
8. The worker reports applied/failed status. Events record generation, review decision, claim, lease recovery and result.

## API

- `POST /api/v1/engineering-tasks/{task_id}/generate`
- `GET /api/v1/engineering-changes`
- `GET /api/v1/engineering-changes/{change_set_id}`
- `POST /api/v1/engineering-changes/{change_set_id}/approve`
- `POST /api/v1/engineering-changes/{change_set_id}/reject`
- `GET /api/v1/workers/{worker_id}/engineering-changes/next`
- `POST /api/v1/workers/{worker_id}/engineering-changes/result`

All endpoints use the existing shared bearer-token authentication. Worker apply requests remain worker-initiated.

## Safety constraints

- HP remains the only inference host; Ollama remains local/private-LAN only.
- All inference uses the existing single global inference lease; no parallel agents or model calls are introduced.
- The generator has no tools, shell or filesystem access.
- Only approved M4.2 tasks can generate proposals.
- Generation stores proposals only; a second explicit approval is required before workspace modification.
- M4.3 is deliberately create-new-files-only. Existing files are never overwritten. Paths must be relative, cannot traverse parents, and cannot target `.git`, `.venv` or `__pycache__`.
- Limits: 8 files, 128 KiB per file, 512 KiB total.
- Worker validates workspace-root containment and rejects symlink traversal and existing targets.
- Worker operation is limited to writing the approved text file contents. No shell commands, builds, tests, deployments or arbitrary task execution are available.
- Apply leases are recoverable after worker failure. Audit events preserve each lifecycle transition.

## Out of scope

Editing/replacing existing files, diff/patch application, source-context indexing, build/test execution, arbitrary shell commands, deployment and remote desktop control are not part of M4.3. Existing-file edits require a separately designed, hash-guarded patch workflow and explicit acceptance.

## Automated validation

Tests cover approved-task gating, local-model response parsing, global inference lease usage, path and size validation, proposal persistence, review decisions, worker claim/result lifecycle, audit events, create-only worker writes and overwrite rejection.

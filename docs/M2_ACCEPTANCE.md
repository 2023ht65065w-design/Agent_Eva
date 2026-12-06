# M2 acceptance — Independent VS Code extension

## Implemented in this package
- [x] Independent VS Code extension project, separate from the FastAPI server and worker packages.
- [x] Connect to the existing HP control plane using its current REST API and shared bearer token.
- [x] Store the token in VS Code Secret Storage.
- [x] Read health, projects, workers and task status.
- [x] Detect a project from the opened workspace and the existing worker-specific workspace mapping.
- [x] Manual project selection fallback.
- [x] Browse/open local workspace files with common generated/dependency directories excluded.
- [x] Queue only a user-confirmed built-in ping task.
- [x] Activity Bar tree and status-bar connection state.
- [x] No changes to server database/API, worker protocol, task safety boundary or frozen node roles.

## Explicit exclusions
- No requirement-to-code agent execution.
- No source upload, remote source editing or patch application.
- No build/test/terminal execution or deployment.
- No local model runtime, RAG, Manager/Developer/Tester agents or inference.
- No parallel AI agent execution. The global `MAX_ACTIVE_AI_AGENTS = 1` policy remains mandatory for future runtime implementation.

## Verification
- [ ] TypeScript compile.
- [ ] Extension package validation / VS Code Extension Development Host launch.
- [ ] Live connection to HP server from Alienware Windows VS Code.
- [ ] Automatic project detection for a mapped Alienware workspace.
- [ ] Worker/task status refresh.
- [ ] Explicitly confirmed ping task round-trip.
- [ ] Repeat connection and workspace detection on Alienware Ubuntu VS Code.

M2 is not accepted until the live Windows VS Code integration is verified. Ubuntu extension validation is a separate cross-platform check.

# M4.4 acceptance — controlled C++ build and execution

## Scope
- Fixed-policy C++17 build and run for a source file from an applied M4.3 proposal.
- Separate approval, worker lease, source hash verification, workspace containment and audited result.
- Alienware-local server/worker launcher default; HP remains a future additional worker.

## Security boundaries
- No shell, arbitrary command, custom flags, scripts, CMake/Make or deployment.
- Fixed compiler flags: `g++ -std=c++17 -Wall -Wextra -Wpedantic -O2`.
- Build timeout: 60 seconds; run timeout: 10 seconds. Both compilation and execution use bubblewrap.
- Linux execution requires bubblewrap and fails closed without it.
- Network isolated, host filesystem read-only, private `/tmp`, no stdin/arguments.
- Captured stdout/stderr bounded to 32 KiB each.
- Execution request is separately approved after M4.3 file application.

## Validation
- [ ] Server and worker unit/integration tests pass on Alienware.
- [ ] Build wheel/package checks pass.
- [ ] Alienware launcher defaults to localhost without prompting.
- [ ] Request remains pending until explicit execution approval.
- [ ] Rejected request is never claimed by a worker.
- [ ] Worker rejects source hash mismatch and unsafe paths.
- [ ] Missing bubblewrap fails closed; no unsandboxed fallback.
- [ ] With bubblewrap available, approved C++ program builds and runs; logs and exit codes appear in dashboard.
- [ ] Worker result is accepted only for the active lease and assigned worker.
- [ ] HP remains inactive and is not required for M4.4.

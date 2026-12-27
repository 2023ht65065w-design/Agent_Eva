# M4.5 — Controlled Testing Framework

## Scope
M4.5 adds approval-gated execution of C++ test translation units that are included in an applied M4.3 change set. The first implementation supports `unit` and `integration` labels, fixed C++17 compilation, SHA-256 verification, bounded output, 60-second build and 30-second test timeouts, and fail-closed Bubblewrap execution with network isolation, a read-only root/workspace and private `/tmp`.

## Workflow
1. Generate and apply a proposal containing the C++ test source.
2. From the applied proposal, request tests and select `unit` or `integration`.
3. Explicitly approve the test request in the dashboard.
4. The assigned worker claims it through authenticated worker-initiated polling, verifies the approved source hash, compiles with fixed flags and runs it in Bubblewrap.
5. The server records the result and audit event.

## Test source contract
A test source is a normal C++17 translation unit with its own test `main`. It should include the project headers/interfaces it exercises and return zero only when all assertions/checks pass. This release does not accept shell commands, custom compiler flags, executable arguments, external test runners, network access, or arbitrary source paths. The test source must be part of the applied proposal.

## Security and limits
- Test requests require separate approval.
- Source path is relative, bounded, C++ only, and must be present in the applied proposal.
- SHA-256 is checked on the worker before compilation.
- Worker identity and lease are checked when returning results.
- Compiler/test execution is fixed-policy, network-isolated, read-only except private temporary storage and temporary artifact storage.
- Test stdout/stderr are truncated to 32 KiB each.
- Existing M4.4 build/run endpoints and database rows are retained. Database migration is additive.

## Acceptance status
Automated tests must pass on the user's Alienware environment. Real Bubblewrap unit and integration test runs remain to be validated there before M4.5 is accepted.

## Example: test the existing calculator implementation

A proposal can add `tests/calculator_unit.cpp` with the following content. The macro renames the demo `main` while including the approved implementation, allowing the test translation unit to exercise its functions without changing `calculator.cpp`:

```cpp
#include <cassert>
#define main calculator_demo_main
#include "../calculator.cpp"
#undef main

int main() {
    assert(add(10.0, 5.0) == 15.0);
    assert(subtract(10.0, 5.0) == 5.0);
    assert(multiply(10.0, 5.0) == 50.0);
    assert(divide(10.0, 5.0) == 2.0);
    assert(divide(10.0, 0.0) == 0.0);
    return 0;
}
```

The expected division-by-zero diagnostic is written to stderr by the existing implementation; the test still passes when the process returns zero. This is a basic unit-test pattern for the current single-file demo, not a replacement for separating production code into headers/implementation files as the project grows.

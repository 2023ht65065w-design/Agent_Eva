# M4.1 Acceptance — Dashboard Reliability and Responsive UI

## Scope

M4.1 improves the existing Agent_Eva Control Center without changing the frozen deployment architecture, API authentication model, worker protocol, database model, or global sequential inference policy.

## Changes

- Added a branded SVG favicon at `/favicon.svg`.
- Added the SVG to setuptools package data so installed wheels include it.
- Refined dashboard spacing, typography, focus states, tables, and responsive layouts for desktop, tablet, and narrow mobile viewports.
- Prevented overlapping dashboard refresh requests and disabled the Refresh button while a refresh is in progress.
- Added Enter-key support to submit the shared-token connection control.
- Preserved existing worker, project, task, and AI-runtime dashboard operations.

## Automated acceptance tests

- `test_dashboard_favicon_is_served_as_svg`
- `test_dashboard_includes_responsive_and_runtime_ui`
- Existing server API tests remain in place.

## Safety and architecture

- No new dependencies.
- No new task types.
- No arbitrary command execution or source modification.
- No cloud inference fallback.
- Global AI inference remains sequential and limited to one active inference.
- Shared token remains in browser `sessionStorage`; it is not embedded in the page or logged.

## Validation status

Validated in the provided source snapshot:
- Server suite: 30 passed.
- The two new dashboard regression tests pass.
- Browser visual validation on iPad and desktop still requires running the updated build in the user's environment.

## Manual verification

1. Restart Agent_Eva server using the existing launcher.
2. Open `/` and connect with the shared token.
3. Confirm the browser tab displays the Agent_Eva favicon.
4. Confirm worker, project, task, and AI runtime panels populate.
5. Resize the browser to tablet/mobile width and confirm panels stack and tables scroll horizontally.
6. Use Refresh repeatedly and confirm only one refresh request is active at a time.

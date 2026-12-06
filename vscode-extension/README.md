# Agent_Eva VS Code Extension — M2

The independent VS Code extension connects to the existing Agent_Eva HP FastAPI control plane. It does not start workers, AI agents, builds, tests, shell commands or source modifications.

## M2 scope

- Connect to the HP server using the existing shared bearer token.
- Store the token in VS Code Secret Storage (never in workspace settings or source files).
- Read project, worker and task status from existing authenticated APIs.
- Detect the current VS Code workspace against registered per-worker project workspace mappings.
- Allow manual project selection when automatic path matching is not possible.
- Browse files under the currently opened VS Code workspace, excluding common dependency/build folders. Files are opened locally; their contents are not uploaded to Agent_Eva.
- Queue only the existing harmless `ping` task, after explicit user confirmation.
- Show connection and server version in the Agent_Eva Activity Bar view and status bar.

## Safety boundary

M2 is a read-only editor integration except for the explicitly confirmed `ping` task request. It does not send source contents to the server, write source files, run terminal commands, invoke compilers/test runners, deploy software, or run AI inference. The server continues to accept only the built-in ping task. The global one-active-AI-agent policy remains a future runtime constraint and is not claimed as implemented by this extension.

## Build

Requires VS Code 1.85+ and Node.js 18+ (included in supported VS Code extension hosts).

No build step is required; the extension is implemented in JavaScript. Run its local checks with:

```bash
cd vscode-extension
npm test
```

## Install in VS Code

1. Open the `vscode-extension` folder in VS Code.
2. Press `F5` to launch an Extension Development Host (select **VS Code Extension Development** if prompted).
3. In the new VS Code window, run **Agent_Eva: Connect to Server** from the Command Palette.
4. Enter the HP server URL (for example `http://192.168.1.12:8765`) and the shared Agent_Eva token.
5. Open a project folder whose path is mapped to a registered Agent_Eva worker. The extension attempts to detect the project automatically.

For a packaged `.vsix`, run `npx @vscode/vsce package` from this folder, then use **Extensions: Install from VSIX...** in VS Code.

## Settings

- `agentEva.serverUrl`: HP control-plane URL. Use the HP private-LAN address from Alienware; do not expose the server publicly.
- `agentEva.workerId`: optional worker ID to constrain workspace matching. Leave blank for automatic mapping detection.
- `agentEva.maxWorkspaceFiles`: maximum file count shown by the workspace browser (default 200).

## Troubleshooting

- If the server is on HP and VS Code is on Alienware, do not use `127.0.0.1`; use the HP private-LAN IP.
- Confirm the HP server is running and the Alienware device is on the same trusted LAN/VPN.
- If authentication fails, reconnect and enter the current shared token. The token is stored using VS Code Secret Storage.
- If no project is detected, check the project worker workspace mapping in the Agent_Eva dashboard, or use **Agent_Eva: Select Project**.

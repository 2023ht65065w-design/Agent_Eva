const vscode = require('vscode');
const path = require('node:path');
const { AgentEvaApi } = require('./api');
const { AgentEvaTreeProvider } = require('./provider');
const { findWorkspaceMatches } = require('./workspace');

const TOKEN_KEY = 'agentEva.sharedToken';

function activate(context) {
  const provider = new AgentEvaTreeProvider();
  const tree = vscode.window.createTreeView('agentEva.overview', { treeDataProvider: provider, showCollapseAll: true });
  context.subscriptions.push(tree);
  const status = vscode.window.createStatusBarItem(vscode.StatusBarAlignment.Left, 50);
  status.command = 'agentEva.showConnection';
  status.show();
  context.subscriptions.push(status);

  let lastState = { connected: false, workers: [], tasks: [] };
  let api;
  let projects = [];
  let selectedProjectId = context.workspaceState.get('selectedProjectId');

  const publish = state => {
    lastState = state;
    provider.update(state);
    status.text = state.connected ? '$(plug) Agent_Eva: Connected' : '$(debug-disconnect) Agent_Eva: Offline';
    status.tooltip = state.error || state.serverVersion || 'Agent_Eva connection status';
  };

  const makeApi = async () => {
    const config = vscode.workspace.getConfiguration('agentEva');
    const url = config.get('serverUrl', 'http://127.0.0.1:8765').trim().replace(/\/$/, '');
    const token = await context.secrets.get(TOKEN_KEY);
    if (!token) throw new Error('Shared token is not configured. Run Agent_Eva: Connect to Server.');
    if (!/^https?:\/\//i.test(url)) throw new Error('Server URL must start with http:// or https://');
    return new AgentEvaApi(url, token);
  };

  const refresh = async (quiet = false) => {
    try {
      api = await makeApi();
      const [health, nextProjects, workers, tasks] = await Promise.all([api.health(), api.projects(), api.workers(), api.tasks()]);
      projects = nextProjects;
      const folder = vscode.workspace.workspaceFolders?.[0];
      const workspacePath = folder?.uri.fsPath;
      const preferredWorker = vscode.workspace.getConfiguration('agentEva').get('workerId', '').trim();
      const matches = workspacePath ? findWorkspaceMatches(projects, workspacePath, preferredWorker) : [];
      const match = matches[0];
      let selectedProject = projects.find(p => p.project_id === selectedProjectId);
      if (match) {
        selectedProject = match.project;
        selectedProjectId = match.project.project_id;
        await context.workspaceState.update('selectedProjectId', selectedProjectId);
      }
      publish({ connected: true, serverVersion: health.version, workspaceName: folder?.name, match, selectedProject, workers, tasks });
      if (!quiet) vscode.window.setStatusBarMessage('Agent_Eva status refreshed', 2500);
    } catch (error) {
      api = undefined;
      publish({ connected: false, workspaceName: vscode.workspace.workspaceFolders?.[0]?.name, workers: [], tasks: [],
        error: error instanceof Error ? error.message : String(error) });
      if (!quiet) vscode.window.showErrorMessage(`Agent_Eva: ${error instanceof Error ? error.message : String(error)}`);
    }
  };

  context.subscriptions.push(
    vscode.commands.registerCommand('agentEva.connect', async () => {
      const current = vscode.workspace.getConfiguration('agentEva').get('serverUrl', 'http://127.0.0.1:8765');
      const url = await vscode.window.showInputBox({ prompt: 'HP Agent_Eva server URL', value: current, ignoreFocusOut: true,
        validateInput: value => /^https?:\/\//i.test(value.trim()) ? undefined : 'Enter a URL starting with http:// or https://' });
      if (!url) return;
      const token = await vscode.window.showInputBox({ prompt: 'Agent_Eva shared token', password: true, ignoreFocusOut: true });
      if (!token) return;
      await vscode.workspace.getConfiguration('agentEva').update('serverUrl', url.trim().replace(/\/$/, ''), vscode.ConfigurationTarget.Global);
      await context.secrets.store(TOKEN_KEY, token);
      await refresh();
    }),
    vscode.commands.registerCommand('agentEva.disconnect', async () => {
      await context.secrets.delete(TOKEN_KEY);
      api = undefined;
      publish({ connected: false, workers: [], tasks: [], workspaceName: vscode.workspace.workspaceFolders?.[0]?.name });
      vscode.window.showInformationMessage('Agent_Eva token removed from VS Code Secret Storage.');
    }),
    vscode.commands.registerCommand('agentEva.refresh', () => refresh()),
    vscode.commands.registerCommand('agentEva.showConnection', async () => {
      const url = vscode.workspace.getConfiguration('agentEva').get('serverUrl', 'http://127.0.0.1:8765');
      const message = lastState.connected ? `Connected to ${url} (server ${lastState.serverVersion})` : `Not connected. ${lastState.error || ''}`;
      const choice = await vscode.window.showInformationMessage(message, 'Connect', 'Refresh');
      if (choice === 'Connect') await vscode.commands.executeCommand('agentEva.connect');
      if (choice === 'Refresh') await refresh();
    }),
    vscode.commands.registerCommand('agentEva.selectProject', async () => {
      if (!api) await refresh(true);
      if (!api) return;
      const activeProjects = projects.filter(p => p.status !== 'archived');
      if (!activeProjects.length) { vscode.window.showWarningMessage('No active projects returned by Agent_Eva.'); return; }
      const picked = await vscode.window.showQuickPick(activeProjects.map(project => ({ label: project.name,
        description: project.project_id, detail: `Primary worker: ${project.worker_id}`, project })),
      { placeHolder: 'Select the Agent_Eva project for this VS Code workspace' });
      if (!picked) return;
      selectedProjectId = picked.project.project_id;
      await context.workspaceState.update('selectedProjectId', selectedProjectId);
      await refresh(true);
      vscode.window.showInformationMessage(`Selected Agent_Eva project: ${picked.project.name}`);
    }),
    vscode.commands.registerCommand('agentEva.openProjectFiles', async () => {
      const folder = vscode.workspace.workspaceFolders?.[0];
      if (!folder) { vscode.window.showWarningMessage('Open a project folder in VS Code first.'); return; }
      const maxFiles = vscode.workspace.getConfiguration('agentEva').get('maxWorkspaceFiles', 200);
      const uris = await vscode.workspace.findFiles('**/*', '**/{.git,node_modules,.venv,venv,dist,build,__pycache__}/**', maxFiles);
      if (!uris.length) { vscode.window.showInformationMessage('No workspace files found.'); return; }
      const picked = await vscode.window.showQuickPick(uris.map(uri => ({ label: path.relative(folder.uri.fsPath, uri.fsPath), uri })),
        { placeHolder: `Workspace files (first ${maxFiles} matches; dependency/build folders excluded)` });
      if (picked) {
        const document = await vscode.workspace.openTextDocument(picked.uri);
        await vscode.window.showTextDocument(document, { preview: true });
      }
    }),
    vscode.commands.registerCommand('agentEva.queuePing', async () => {
      if (!api) await refresh(true);
      if (!api) return;
      const project = lastState.match?.project || lastState.selectedProject;
      if (!project) { vscode.window.showWarningMessage('No Agent_Eva project selected or detected.'); return; }
      const workerId = lastState.match?.workerId || project.worker_id;
      const confirm = await vscode.window.showWarningMessage(`Queue a harmless ping task for ${project.name} on ${workerId}?`, { modal: true }, 'Queue Ping');
      if (confirm !== 'Queue Ping') return;
      try {
        const task = await api.queuePing(project.project_id, workerId);
        vscode.window.showInformationMessage(`Ping task queued: ${task.task_id}`);
        await refresh(true);
      } catch (error) {
        vscode.window.showErrorMessage(`Could not queue ping: ${error instanceof Error ? error.message : String(error)}`);
      }
    })
  );

  context.subscriptions.push(vscode.workspace.onDidChangeWorkspaceFolders(() => refresh(true)));
  refresh(true);
}

function deactivate() { /* Extension does not start background processes. */ }
module.exports = { activate, deactivate };

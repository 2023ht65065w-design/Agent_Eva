const vscode = require('vscode');

class EvaItem extends vscode.TreeItem {
  constructor(label, description, collapsible = vscode.TreeItemCollapsibleState.None, command) {
    super(label, collapsible);
    this.description = description;
    this.command = command;
  }
}

class AgentEvaTreeProvider {
  constructor() {
    this.changed = new vscode.EventEmitter();
    this.onDidChangeTreeData = this.changed.event;
    this.state = { connected: false, workers: [], tasks: [] };
  }

  update(state) { this.state = state; this.changed.fire(); }
  getTreeItem(element) { return element; }

  getChildren(element) {
    if (element) return element.children || [];
    const s = this.state;
    const rows = [new EvaItem(s.connected ? 'Connected to Agent_Eva' : 'Not connected', s.serverVersion ? `Server ${s.serverVersion}` : undefined,
      vscode.TreeItemCollapsibleState.None, { command: 'agentEva.showConnection', title: 'Connection details' })];
    if (s.error) rows.push(new EvaItem('Connection error', s.error));
    rows.push(new EvaItem('Workspace', s.workspaceName || 'No folder open'));
    if (s.match) {
      rows.push(new EvaItem('Detected project', `${s.match.project.name} · ${s.match.project.project_id}`));
      rows.push(new EvaItem('Mapped worker', s.match.workerId));
      const validation = s.match.project.workspace_validation?.[s.match.workerId]?.status || 'not_checked';
      rows.push(new EvaItem('Workspace validation', validation));
    } else if (s.selectedProject) {
      rows.push(new EvaItem('Selected project', `${s.selectedProject.name} · no exact workspace match`));
    } else rows.push(new EvaItem('Project', 'No project detected — select one'));

    const workers = new EvaItem(`Workers (${s.workers.length})`, undefined, vscode.TreeItemCollapsibleState.Collapsed);
    workers.children = s.workers.map(w => new EvaItem(w.name, `${w.effective_status} · ${w.worker_id}`));
    rows.push(workers);
    const tasks = new EvaItem(`Recent tasks (${s.tasks.length})`, undefined, vscode.TreeItemCollapsibleState.Collapsed);
    tasks.children = s.tasks.slice(0, 8).map(t => new EvaItem(`${t.task_type} · ${t.status}`, `${t.task_id} · ${t.project_id}`));
    rows.push(tasks);
    rows.push(new EvaItem('Refresh status', undefined, vscode.TreeItemCollapsibleState.None, { command: 'agentEva.refresh', title: 'Refresh' }));
    rows.push(new EvaItem('Select project', undefined, vscode.TreeItemCollapsibleState.None, { command: 'agentEva.selectProject', title: 'Select project' }));
    rows.push(new EvaItem('Browse workspace files', undefined, vscode.TreeItemCollapsibleState.None, { command: 'agentEva.openProjectFiles', title: 'Browse files' }));
    rows.push(new EvaItem('Queue safe worker ping', undefined, vscode.TreeItemCollapsibleState.None, { command: 'agentEva.queuePing', title: 'Queue ping' }));
    return rows;
  }
}

module.exports = { AgentEvaTreeProvider };

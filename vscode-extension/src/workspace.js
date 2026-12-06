const path = require('node:path');

function normalized(value, platform = process.platform) {
  const resolved = path.resolve(value);
  return platform === 'win32' ? resolved.toLowerCase() : resolved;
}

function workspaceContains(mappedWorkspace, openedWorkspace, platform = process.platform) {
  const root = normalized(mappedWorkspace, platform);
  const opened = normalized(openedWorkspace, platform);
  const relative = path.relative(root, opened);
  return relative === '' || (!relative.startsWith(`..${path.sep}`) && relative !== '..' && !path.isAbsolute(relative));
}

function findWorkspaceMatches(projects, openedWorkspace, preferredWorkerId = '') {
  const matches = [];
  for (const project of projects) {
    if (project.status === 'archived') continue;
    for (const [workerId, mappedPath] of Object.entries(project.worker_workspaces || {})) {
      if (preferredWorkerId && workerId !== preferredWorkerId) continue;
      if (workspaceContains(mappedPath, openedWorkspace)) matches.push({ project, workerId, mappedPath });
    }
  }
  return matches.sort((a, b) => a.project.name.localeCompare(b.project.name));
}

module.exports = { workspaceContains, findWorkspaceMatches };

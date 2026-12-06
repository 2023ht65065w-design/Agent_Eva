const test = require('node:test');
const assert = require('node:assert/strict');
const { workspaceContains, findWorkspaceMatches } = require('../src/workspace');

test('workspace root matches itself and nested folders', () => {
  assert.equal(workspaceContains('/home/dev/project', '/home/dev/project'), true);
  assert.equal(workspaceContains('/home/dev/project', '/home/dev/project/src'), true);
});

test('workspace matching rejects sibling and parent paths', () => {
  assert.equal(workspaceContains('/home/dev/project', '/home/dev/project-old'), false);
  assert.equal(workspaceContains('/home/dev/project', '/home/dev'), false);
});

test('project matching detects the mapped worker and skips archived projects', () => {
  const projects = [
    { project_id: 'one', name: 'One', status: 'active', worker_workspaces: { 'alienware-windows': '/work/app' } },
    { project_id: 'two', name: 'Two', status: 'archived', worker_workspaces: { 'alienware-windows': '/work/app' } }
  ];
  const matches = findWorkspaceMatches(projects, '/work/app/src');
  assert.equal(matches.length, 1);
  assert.equal(matches[0].project.project_id, 'one');
  assert.equal(matches[0].workerId, 'alienware-windows');
});

test('preferred worker filters project workspace matches', () => {
  const projects = [{ project_id: 'one', name: 'One', status: 'active', worker_workspaces: {
    'hp-ubuntu': '/work/app', 'alienware-windows': '/work/app'
  } }];
  const matches = findWorkspaceMatches(projects, '/work/app', 'alienware-windows');
  assert.equal(matches.length, 1);
  assert.equal(matches[0].workerId, 'alienware-windows');
});

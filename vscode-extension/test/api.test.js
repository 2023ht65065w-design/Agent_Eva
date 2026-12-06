const test = require('node:test');
const assert = require('node:assert/strict');
const { AgentEvaApi } = require('../src/api');

test('API client sends bearer token for protected requests', async () => {
  const originalFetch = global.fetch;
  let captured;
  global.fetch = async (url, init) => {
    captured = { url, init };
    return new Response(JSON.stringify([{ project_id: 'cpp-test' }]), { status: 200, headers: { 'content-type': 'application/json' } });
  };
  try {
    const api = new AgentEvaApi('http://127.0.0.1:8765/', 'secret-token');
    const projects = await api.projects();
    assert.equal(projects[0].project_id, 'cpp-test');
    assert.equal(captured.url, 'http://127.0.0.1:8765/api/v1/projects');
    assert.equal(captured.init.headers.Authorization, 'Bearer secret-token');
  } finally { global.fetch = originalFetch; }
});

test('extension can submit only the existing ping task type', async () => {
  const originalFetch = global.fetch;
  let payload;
  global.fetch = async (_url, init) => {
    payload = JSON.parse(init.body);
    return new Response(JSON.stringify({ task_id: 'task-1', status: 'queued' }), { status: 200 });
  };
  try {
    const api = new AgentEvaApi('http://localhost:8765', 'token');
    const result = await api.queuePing('cpp-test', 'alienware-windows');
    assert.equal(result.status, 'queued');
    assert.equal(payload.task_type, 'ping');
    assert.equal(payload.assignment_mode, 'manual');
    assert.equal(payload.worker_id, 'alienware-windows');
  } finally { global.fetch = originalFetch; }
});

test('API client surfaces server authentication errors', async () => {
  const originalFetch = global.fetch;
  global.fetch = async () => new Response(JSON.stringify({ detail: 'Invalid worker/server token' }), { status: 401 });
  try {
    const api = new AgentEvaApi('http://localhost:8765', 'bad-token');
    await assert.rejects(api.projects(), /401: Invalid worker\/server token/);
  } finally { global.fetch = originalFetch; }
});

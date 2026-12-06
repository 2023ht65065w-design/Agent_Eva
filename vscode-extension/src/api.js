class AgentEvaApi {
  constructor(baseUrl, token) {
    this.baseUrl = baseUrl.replace(/\/$/, '');
    this.token = token;
  }

  async request(route, init = {}) {
    const response = await fetch(`${this.baseUrl}${route}`, {
      ...init,
      headers: {
        Authorization: `Bearer ${this.token}`,
        Accept: 'application/json',
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...(init.headers || {})
      },
      signal: AbortSignal.timeout(10000)
    });
    const body = await response.text();
    if (!response.ok) {
      let detail = body || response.statusText;
      try { detail = JSON.parse(body).detail || detail; } catch { /* non-JSON response */ }
      throw new Error(`Agent_Eva server returned ${response.status}: ${detail}`);
    }
    return body ? JSON.parse(body) : undefined;
  }

  async health() {
    const response = await fetch(`${this.baseUrl}/health`, { signal: AbortSignal.timeout(5000) });
    if (!response.ok) throw new Error(`Health check failed: HTTP ${response.status}`);
    return response.json();
  }

  projects() { return this.request('/api/v1/projects'); }
  workers() { return this.request('/api/v1/workers'); }
  tasks() { return this.request('/api/v1/tasks'); }
  overview() { return this.request('/api/v1/overview'); }
  project(projectId) { return this.request(`/api/v1/projects/${encodeURIComponent(projectId)}`); }
  queuePing(projectId, workerId) {
    return this.request('/api/v1/tasks', {
      method: 'POST',
      body: JSON.stringify({ project_id: projectId, task_type: 'ping', assignment_mode: 'manual', worker_id: workerId })
    });
  }
}

module.exports = { AgentEvaApi };

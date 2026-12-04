# Agent_Eva strict AI-agent execution policy

**Status: mandatory architecture constraint. Changes require an explicit architecture review and user approval.**

```text
MAX_ACTIVE_AI_AGENTS = 1
AGENT_EXECUTION_MODE = SEQUENTIAL
ALLOW_PARALLEL_AI_AGENTS = false
INACTIVE_AGENT_STATE = SUSPENDED
SCOPE = GLOBAL_AGENT_EVA_PLATFORM
```

## Required behaviour

1. Only one AI agent may perform inference, tool calls or task execution at a time.
2. Manager, Developer, Tester and future roles take turns; they never run concurrently.
3. Every inactive agent remains suspended/idle, with no background inference, polling loop or resource-consuming process.
4. Handoff is an explicit state transition: the current agent checkpoints its state and releases the global execution permit before the next agent can acquire it.
5. The permit is global across HP, Alienware and future nodes. A per-worker mutex is insufficient.
6. The permit must be persisted or leased centrally, with crash/restart recovery and fencing against stale owners.
7. Agent context is stored as data and restored only when that agent becomes the sole active agent.

## Scope distinction

This rule limits AI-agent execution. It does not prohibit multiple worker daemons from maintaining low-cost authenticated heartbeats and reporting hardware capabilities. It also does not imply that M1.2 already contains AI agents; M1.2 remains a worker-management and safe ping milestone.

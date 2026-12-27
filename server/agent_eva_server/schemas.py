from typing import Any

from pydantic import BaseModel, Field


class WorkerRegister(BaseModel):
    worker_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=100)
    metadata: dict[str, Any] = Field(default_factory=dict)


class WorkerHeartbeat(BaseModel):
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProjectCreate(BaseModel):
    project_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    worker_id: str = Field(min_length=1, max_length=100)
    workspace: str = Field(min_length=1, max_length=1000)
    worker_workspaces: dict[str, str] = Field(default_factory=dict)


class TaskCreate(BaseModel):
    project_id: str = Field(min_length=1, max_length=100)
    task_type: str = "ping"
    max_attempts: int = Field(default=2, ge=1, le=5)
    assignment_mode: str = Field(default="manual", pattern="^(manual|automatic)$")
    worker_id: str | None = Field(default=None, min_length=1, max_length=100)
    min_memory_bytes: int = Field(default=0, ge=0)
    required_tools: list[str] = Field(default_factory=list, max_length=30)
    requires_nvidia: bool = False


class EngineeringTaskCreate(BaseModel):
    project_id: str = Field(min_length=1, max_length=100)
    title: str = Field(min_length=3, max_length=200)
    description: str = Field(min_length=10, max_length=10000)
    requirements: list[str] = Field(min_length=1, max_length=30)
    acceptance_criteria: list[str] = Field(min_length=1, max_length=30)


class TaskApprovalDecision(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class TaskResult(BaseModel):
    task_id: str = Field(min_length=1, max_length=100)
    worker_id: str = Field(min_length=1, max_length=100)
    status: str
    result: dict[str, Any] = Field(default_factory=dict)


class ProjectUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    worker_id: str | None = Field(default=None, min_length=1, max_length=100)
    workspace: str | None = Field(default=None, min_length=1, max_length=1000)


class WorkspaceMapping(BaseModel):
    workspace: str = Field(min_length=1, max_length=1000)


class AIGenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    model: str | None = Field(default=None, min_length=1, max_length=200)
    system: str | None = Field(default=None, max_length=4000)


class EngineeringChangeGenerate(BaseModel):
    model: str | None = Field(default=None, min_length=1, max_length=200)


class EngineeringChangeDecision(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class EngineeringChangeResult(BaseModel):
    change_set_id: str = Field(min_length=1, max_length=100)
    worker_id: str = Field(min_length=1, max_length=100)
    status: str = Field(pattern="^(applied|failed)$")
    result: dict[str, Any] = Field(default_factory=dict)


class EngineeringExecutionCreate(BaseModel):
    source_path: str = Field(min_length=1, max_length=300)


class EngineeringExecutionDecision(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class EngineeringExecutionResult(BaseModel):
    execution_id: str = Field(min_length=1, max_length=100)
    worker_id: str = Field(min_length=1, max_length=100)
    status: str = Field(pattern="^(completed|failed)$")
    result: dict[str, Any] = Field(default_factory=dict)


class EngineeringTestCreate(BaseModel):
    test_type: str = Field(pattern="^(unit|integration)$")
    test_source_path: str = Field(min_length=1, max_length=300)


class EngineeringTestDecision(BaseModel):
    comment: str | None = Field(default=None, max_length=2000)


class EngineeringTestResult(BaseModel):
    test_id: str = Field(min_length=1, max_length=100)
    worker_id: str = Field(min_length=1, max_length=100)
    status: str = Field(pattern="^(completed|failed)$")
    result: dict[str, Any] = Field(default_factory=dict)

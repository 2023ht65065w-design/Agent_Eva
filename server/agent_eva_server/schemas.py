from typing import Any

from pydantic import BaseModel, Field


class WorkerRegister(BaseModel):
    worker_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=100)
    metadata: dict[str, Any] = Field(default_factory=dict)


class ProjectCreate(BaseModel):
    project_id: str = Field(min_length=1, max_length=100)
    name: str = Field(min_length=1, max_length=200)
    worker_id: str = Field(min_length=1, max_length=100)
    workspace: str = Field(min_length=1, max_length=1000)


class TaskCreate(BaseModel):
    project_id: str = Field(min_length=1, max_length=100)
    task_type: str = "ping"
    max_attempts: int = Field(default=2, ge=1, le=5)


class TaskResult(BaseModel):
    task_id: str = Field(min_length=1, max_length=100)
    worker_id: str = Field(min_length=1, max_length=100)
    status: str
    result: dict[str, Any] = Field(default_factory=dict)

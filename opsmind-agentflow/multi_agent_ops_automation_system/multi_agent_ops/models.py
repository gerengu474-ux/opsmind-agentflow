from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, model_validator


class WorkflowStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    FAILED = "failed"


class TaskStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    WAITING_APPROVAL = "waiting_approval"
    APPROVED = "approved"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class EventType(str, Enum):
    WORKFLOW_CREATED = "workflow_created"
    WORKFLOW_STARTED = "workflow_started"
    WORKFLOW_COMPLETED = "workflow_completed"
    WORKFLOW_FAILED = "workflow_failed"
    TASK_STARTED = "task_started"
    TASK_COMPLETED = "task_completed"
    TASK_FAILED = "task_failed"
    TASK_SKIPPED = "task_skipped"
    TASK_WAITING_APPROVAL = "task_waiting_approval"
    TASK_APPROVED = "task_approved"
    TASK_REJECTED = "task_rejected"
    TOOL_CALLED = "tool_called"
    AGENT_MESSAGE = "agent_message"


class ConditionOperator(str, Enum):
    EQUALS = "equals"
    NOT_EQUALS = "not_equals"
    EXISTS = "exists"
    NOT_EXISTS = "not_exists"
    GREATER_THAN = "greater_than"
    LESS_THAN = "less_than"
    IN = "in"
    NOT_IN = "not_in"


class TaskCondition(BaseModel):
    """Simple safe condition over previous task output.

    Example:
        {
          "source_task": "incident_summary",
          "path": "severity",
          "operator": "not_equals",
          "value": "normal"
        }
    """

    source_task: str
    path: str
    operator: ConditionOperator
    value: Optional[Any] = None


class TaskSpec(BaseModel):
    id: str = Field(..., description="Unique task id inside the workflow")
    agent: str = Field(..., description="Agent name that should execute the task")
    description: str
    depends_on: List[str] = Field(default_factory=list)
    tool: Optional[str] = None
    input: Dict[str, Any] = Field(default_factory=dict)
    requires_approval: bool = False
    condition: Optional[TaskCondition] = None


class WorkflowCreateRequest(BaseModel):
    name: str
    objective: str
    tasks: List[TaskSpec]

    @model_validator(mode="after")
    def validate_workflow(self) -> "WorkflowCreateRequest":
        ids = [task.id for task in self.tasks]
        if len(ids) != len(set(ids)):
            raise ValueError("Task ids must be unique")
        known = set(ids)
        for task in self.tasks:
            for dep in task.depends_on:
                if dep not in known:
                    raise ValueError(f"Task {task.id} depends on unknown task {dep}")
            if task.condition and task.condition.source_task not in known:
                raise ValueError(
                    f"Task {task.id} condition references unknown task {task.condition.source_task}"
                )
        self._assert_no_cycles(self.tasks)
        return self

    @staticmethod
    def _assert_no_cycles(tasks: List[TaskSpec]) -> None:
        graph = {task.id: set(task.depends_on) for task in tasks}
        visiting = set()
        visited = set()

        def visit(node: str) -> None:
            if node in visiting:
                raise ValueError(f"Cycle detected at task {node}")
            if node in visited:
                return
            visiting.add(node)
            for dep in graph[node]:
                visit(dep)
            visiting.remove(node)
            visited.add(node)

        for node in graph:
            visit(node)


class WorkflowResponse(BaseModel):
    workflow_id: str
    name: str
    objective: str
    status: WorkflowStatus
    created_at: float
    updated_at: float


class TaskResponse(BaseModel):
    workflow_id: str
    task_id: str
    agent: str
    description: str
    depends_on: List[str]
    tool: Optional[str]
    input: Dict[str, Any]
    output: Optional[Dict[str, Any]]
    status: TaskStatus
    retries: int
    error: Optional[str]
    requires_approval: bool
    condition: Optional[TaskCondition]
    created_at: float
    updated_at: float


class ApprovalRequest(BaseModel):
    approved: bool
    comment: Optional[str] = None

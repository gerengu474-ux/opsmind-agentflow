from __future__ import annotations

import asyncio
import logging
from typing import Any, Dict, Optional

from .agents import AgentRegistry
from .config import Settings
from .models import EventType, TaskCondition, TaskResponse, TaskStatus, WorkflowStatus
from .store import Store

logger = logging.getLogger("multi-agent-ops")

TERMINAL_TASK_STATUSES = {TaskStatus.COMPLETED, TaskStatus.SKIPPED}


class WorkflowEngine:
    def __init__(self, store: Store, agents: AgentRegistry, settings: Settings):
        self.store = store
        self.agents = agents
        self.settings = settings
        self._stop = asyncio.Event()

    async def worker_loop(self) -> None:
        logger.info("Workflow worker started")
        while not self._stop.is_set():
            try:
                await self.tick()
            except Exception as exc:
                logger.exception("Worker tick failed: %s", exc)
            await asyncio.sleep(self.settings.poll_interval_seconds)

    def stop(self) -> None:
        self._stop.set()

    async def tick(self) -> None:
        workflows = self.store.list_workflows()
        active = [
            w for w in workflows
            if w.status in {WorkflowStatus.PENDING, WorkflowStatus.RUNNING, WorkflowStatus.WAITING_APPROVAL}
        ]
        for workflow in active:
            await self.progress_workflow(workflow.workflow_id)

    async def progress_workflow(self, workflow_id: str) -> None:
        workflow = self.store.get_workflow(workflow_id)
        tasks = self.store.get_tasks(workflow_id)
        task_map = {task.task_id: task for task in tasks}

        if workflow.status == WorkflowStatus.PENDING:
            self.store.update_workflow_status(workflow_id, WorkflowStatus.RUNNING)
            self.store.log_event(workflow_id, None, EventType.WORKFLOW_STARTED, {})

        if any(task.status == TaskStatus.FAILED for task in tasks):
            self.store.update_workflow_status(workflow_id, WorkflowStatus.FAILED)
            self.store.log_event(workflow_id, None, EventType.WORKFLOW_FAILED, {"reason": "task_failed"})
            return

        if all(task.status in TERMINAL_TASK_STATUSES for task in tasks):
            self.store.update_workflow_status(workflow_id, WorkflowStatus.COMPLETED)
            self.store.log_event(workflow_id, None, EventType.WORKFLOW_COMPLETED, {})
            return

        waiting = [task for task in tasks if task.status == TaskStatus.WAITING_APPROVAL]
        if waiting:
            self.store.update_workflow_status(workflow_id, WorkflowStatus.WAITING_APPROVAL)
            return

        # If an upstream dependency was skipped, skip downstream pending tasks too.
        skipped_any = False
        for task in tasks:
            if task.status == TaskStatus.PENDING and any(
                task_map[dep].status == TaskStatus.SKIPPED for dep in task.depends_on
            ):
                self._skip_task(workflow_id, task.task_id, "dependency_skipped")
                skipped_any = True
        if skipped_any:
            return

        runnable = []
        for task in tasks:
            if task.status != TaskStatus.PENDING:
                continue
            if not self._deps_completed(task, task_map):
                continue
            if task.condition and not self._condition_passed(task.condition, task_map):
                self._skip_task(workflow_id, task.task_id, "condition_not_met")
                continue
            runnable.append(task)

        if not runnable:
            return

        self.store.update_workflow_status(workflow_id, WorkflowStatus.RUNNING)
        await asyncio.gather(*(self.execute_task(workflow_id, task.task_id) for task in runnable))

    def _deps_completed(self, task: TaskResponse, task_map: Dict[str, TaskResponse]) -> bool:
        return all(task_map[dep].status == TaskStatus.COMPLETED for dep in task.depends_on)

    def _skip_task(self, workflow_id: str, task_id: str, reason: str) -> None:
        self.store.update_task(
            workflow_id,
            task_id,
            status=TaskStatus.SKIPPED,
            output={"skipped": True, "reason": reason},
            error=None,
        )
        self.store.log_event(workflow_id, task_id, EventType.TASK_SKIPPED, {"reason": reason})

    def _condition_passed(self, condition: TaskCondition, task_map: Dict[str, TaskResponse]) -> bool:
        source = task_map[condition.source_task]
        value = self._get_path(source.output or {}, condition.path)
        expected = condition.value
        op = condition.operator.value

        if op == "exists":
            return value is not None
        if op == "not_exists":
            return value is None
        if op == "equals":
            return value == expected
        if op == "not_equals":
            return value != expected
        if op == "greater_than":
            return value is not None and expected is not None and value > expected
        if op == "less_than":
            return value is not None and expected is not None and value < expected
        if op == "in":
            return isinstance(expected, list) and value in expected
        if op == "not_in":
            return isinstance(expected, list) and value not in expected
        return False

    @staticmethod
    def _get_path(data: Dict[str, Any], path: str) -> Optional[Any]:
        current: Any = data
        for part in path.split("."):
            if isinstance(current, dict) and part in current:
                current = current[part]
            else:
                return None
        return current

    def _context_for_task(self, workflow_id: str, task: TaskResponse) -> Dict[str, Any]:
        all_tasks = self.store.get_tasks(workflow_id)
        previous_outputs = {
            t.task_id: t.output
            for t in all_tasks
            if t.output is not None and t.status == TaskStatus.COMPLETED
        }
        workflow = self.store.get_workflow(workflow_id)
        return {
            "workflow": workflow.model_dump(),
            "task": task.model_dump(),
            "previous_outputs": previous_outputs,
            "memory": {
                "last_incident": self.store.memory_get("last_incident"),
            },
        }

    async def execute_task(self, workflow_id: str, task_id: str) -> None:
        task = self.store.get_task(workflow_id, task_id)

        if task.requires_approval and task.status == TaskStatus.PENDING:
            self.store.update_task(
                workflow_id,
                task_id,
                status=TaskStatus.WAITING_APPROVAL,
                output={"approval_required": True, "comment": None},
            )
            self.store.log_event(workflow_id, task_id, EventType.TASK_WAITING_APPROVAL, {})
            return

        self.store.update_task(workflow_id, task_id, status=TaskStatus.RUNNING)
        self.store.log_event(workflow_id, task_id, EventType.TASK_STARTED, {"agent": task.agent})

        try:
            agent = self.agents.get(task.agent)
            context = self._context_for_task(workflow_id, task)
            result = await agent.run(task, context)
            self.store.update_task(
                workflow_id,
                task_id,
                status=TaskStatus.COMPLETED,
                output=result.output,
                error=None,
            )
            self.store.log_event(
                workflow_id,
                task_id,
                EventType.AGENT_MESSAGE,
                {"agent": agent.name, "message": result.message},
            )
            self.store.log_event(workflow_id, task_id, EventType.TASK_COMPLETED, {"output": result.output})
            self._update_memory(task_id, result.output)
        except Exception as exc:
            logger.exception("Task failed: workflow=%s task=%s", workflow_id, task_id)
            if task.retries < self.settings.max_retries:
                self.store.update_task(
                    workflow_id,
                    task_id,
                    status=TaskStatus.PENDING,
                    error=str(exc),
                    increment_retries=True,
                )
            else:
                self.store.update_task(
                    workflow_id,
                    task_id,
                    status=TaskStatus.FAILED,
                    error=str(exc),
                    increment_retries=True,
                )
                self.store.log_event(workflow_id, task_id, EventType.TASK_FAILED, {"error": str(exc)})

    def _update_memory(self, task_id: str, output: Dict[str, Any]) -> None:
        if task_id == "incident_summary":
            self.store.memory_set("last_incident", output)

    def approve_task(self, workflow_id: str, task_id: str, approved: bool, comment: Optional[str]) -> None:
        task = self.store.get_task(workflow_id, task_id)
        if task.status != TaskStatus.WAITING_APPROVAL:
            raise ValueError("Task is not waiting for approval")
        if approved:
            self.store.update_task(
                workflow_id,
                task_id,
                status=TaskStatus.COMPLETED,
                output={"approved": True, "comment": comment},
                error=None,
            )
            self.store.log_event(workflow_id, task_id, EventType.TASK_APPROVED, {"comment": comment})
        else:
            self.store.update_task(
                workflow_id,
                task_id,
                status=TaskStatus.FAILED,
                output={"approved": False, "comment": comment},
                error="Rejected by human approver",
            )
            self.store.log_event(workflow_id, task_id, EventType.TASK_REJECTED, {"comment": comment})

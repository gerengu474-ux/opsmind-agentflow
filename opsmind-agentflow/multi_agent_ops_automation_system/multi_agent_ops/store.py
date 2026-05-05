from __future__ import annotations

import json
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import EventType, TaskCondition, TaskResponse, TaskSpec, TaskStatus, WorkflowCreateRequest, WorkflowResponse, WorkflowStatus


class Store:
    def __init__(self, db_path: Path):
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True) if self.db_path.parent != Path(".") else None
        self.init_db()

    @contextmanager
    def connect(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def init_db(self) -> None:
        with self.connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS workflows (
                    workflow_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    objective TEXT NOT NULL,
                    status TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS tasks (
                    workflow_id TEXT NOT NULL,
                    task_id TEXT NOT NULL,
                    agent TEXT NOT NULL,
                    description TEXT NOT NULL,
                    depends_on TEXT NOT NULL,
                    tool TEXT,
                    input TEXT NOT NULL,
                    output TEXT,
                    status TEXT NOT NULL,
                    retries INTEGER NOT NULL DEFAULT 0,
                    error TEXT,
                    requires_approval INTEGER NOT NULL DEFAULT 0,
                    condition TEXT,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    PRIMARY KEY (workflow_id, task_id),
                    FOREIGN KEY (workflow_id) REFERENCES workflows(workflow_id)
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY,
                    workflow_id TEXT,
                    task_id TEXT,
                    event_type TEXT NOT NULL,
                    payload TEXT NOT NULL,
                    created_at REAL NOT NULL
                )
                """
            )
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS memory (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL,
                    updated_at REAL NOT NULL
                )
                """
            )

    def create_workflow(self, request: WorkflowCreateRequest) -> str:
        workflow_id = str(uuid.uuid4())
        now = time.time()
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO workflows VALUES (?, ?, ?, ?, ?, ?)",
                (
                    workflow_id,
                    request.name,
                    request.objective,
                    WorkflowStatus.PENDING.value,
                    now,
                    now,
                ),
            )
            for task in request.tasks:
                conn.execute(
                    """
                    INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        workflow_id,
                        task.id,
                        task.agent,
                        task.description,
                        json.dumps(task.depends_on, ensure_ascii=False),
                        task.tool,
                        json.dumps(task.input, ensure_ascii=False),
                        None,
                        TaskStatus.PENDING.value,
                        0,
                        None,
                        1 if task.requires_approval else 0,
                        task.condition.model_dump_json() if task.condition else None,
                        now,
                        now,
                    ),
                )
        self.log_event(
            workflow_id=workflow_id,
            task_id=None,
            event_type=EventType.WORKFLOW_CREATED,
            payload={"name": request.name, "objective": request.objective},
        )
        return workflow_id

    def list_workflows(self) -> List[WorkflowResponse]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM workflows ORDER BY created_at DESC").fetchall()
        return [self._workflow_from_row(row) for row in rows]

    def get_workflow(self, workflow_id: str) -> WorkflowResponse:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM workflows WHERE workflow_id = ?", (workflow_id,)
            ).fetchone()
        if not row:
            raise KeyError("Workflow not found")
        return self._workflow_from_row(row)

    def get_tasks(self, workflow_id: str) -> List[TaskResponse]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM tasks WHERE workflow_id = ? ORDER BY created_at ASC",
                (workflow_id,),
            ).fetchall()
        return [self._task_from_row(row) for row in rows]

    def get_task(self, workflow_id: str, task_id: str) -> TaskResponse:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM tasks WHERE workflow_id = ? AND task_id = ?",
                (workflow_id, task_id),
            ).fetchone()
        if not row:
            raise KeyError("Task not found")
        return self._task_from_row(row)

    def update_workflow_status(self, workflow_id: str, status: WorkflowStatus) -> None:
        with self.connect() as conn:
            conn.execute(
                "UPDATE workflows SET status = ?, updated_at = ? WHERE workflow_id = ?",
                (status.value, time.time(), workflow_id),
            )

    def update_task(
        self,
        workflow_id: str,
        task_id: str,
        status: Optional[TaskStatus] = None,
        output: Optional[Dict[str, Any]] = None,
        error: Optional[str] = None,
        increment_retries: bool = False,
    ) -> None:
        task = self.get_task(workflow_id, task_id)
        new_status = status.value if status else task.status.value
        if output is not None:
            new_output = json.dumps(output, ensure_ascii=False)
        else:
            new_output = json.dumps(task.output, ensure_ascii=False) if task.output is not None else None
        retries = task.retries + 1 if increment_retries else task.retries
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE tasks
                SET status = ?, output = ?, error = ?, retries = ?, updated_at = ?
                WHERE workflow_id = ? AND task_id = ?
                """,
                (new_status, new_output, error, retries, time.time(), workflow_id, task_id),
            )

    def log_event(
        self,
        workflow_id: Optional[str],
        task_id: Optional[str],
        event_type: EventType,
        payload: Dict[str, Any],
    ) -> None:
        with self.connect() as conn:
            conn.execute(
                "INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)",
                (
                    str(uuid.uuid4()),
                    workflow_id,
                    task_id,
                    event_type.value,
                    json.dumps(payload, ensure_ascii=False),
                    time.time(),
                ),
            )

    def get_events(self, workflow_id: Optional[str] = None) -> List[Dict[str, Any]]:
        with self.connect() as conn:
            if workflow_id:
                rows = conn.execute(
                    "SELECT * FROM events WHERE workflow_id = ? ORDER BY created_at ASC",
                    (workflow_id,),
                ).fetchall()
            else:
                rows = conn.execute("SELECT * FROM events ORDER BY created_at DESC LIMIT 200").fetchall()
        return [dict(row) | {"payload": json.loads(row["payload"])} for row in rows]

    def memory_set(self, key: str, value: Dict[str, Any]) -> None:
        with self.connect() as conn:
            conn.execute(
                "REPLACE INTO memory VALUES (?, ?, ?)",
                (key, json.dumps(value, ensure_ascii=False), time.time()),
            )

    def memory_get(self, key: str) -> Optional[Dict[str, Any]]:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM memory WHERE key = ?", (key,)).fetchone()
        if not row:
            return None
        return json.loads(row["value"])

    def _workflow_from_row(self, row: sqlite3.Row) -> WorkflowResponse:
        return WorkflowResponse(
            workflow_id=row["workflow_id"],
            name=row["name"],
            objective=row["objective"],
            status=WorkflowStatus(row["status"]),
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    def _task_from_row(self, row: sqlite3.Row) -> TaskResponse:
        condition = TaskCondition.model_validate_json(row["condition"]) if row["condition"] else None
        return TaskResponse(
            workflow_id=row["workflow_id"],
            task_id=row["task_id"],
            agent=row["agent"],
            description=row["description"],
            depends_on=json.loads(row["depends_on"]),
            tool=row["tool"],
            input=json.loads(row["input"]),
            output=json.loads(row["output"]) if row["output"] else None,
            status=TaskStatus(row["status"]),
            retries=row["retries"],
            error=row["error"],
            requires_approval=bool(row["requires_approval"]),
            condition=condition,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

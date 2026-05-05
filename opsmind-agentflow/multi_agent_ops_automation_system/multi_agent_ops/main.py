from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional

import uvicorn
from fastapi import FastAPI, HTTPException

from .agents import AgentRegistry, build_default_agents
from .architecture import architecture_payload
from .config import Settings, settings
from .engine import WorkflowEngine
from .models import ApprovalRequest, TaskCondition, TaskSpec, WorkflowCreateRequest, WorkflowResponse
from .store import Store
from .tools import ToolRegistry, build_default_tools

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s",
)
logger = logging.getLogger("multi-agent-ops")


class Runtime:
    def __init__(self, app_settings: Settings):
        self.settings = app_settings
        self.store: Store = Store(app_settings.db_path)
        self.tool_registry: ToolRegistry = build_default_tools()
        self.agent_registry: AgentRegistry = build_default_agents(self.tool_registry)
        self.engine: WorkflowEngine = WorkflowEngine(self.store, self.agent_registry, app_settings)
        self.worker_task: Optional[asyncio.Task] = None


def create_app(app_settings: Settings = settings) -> FastAPI:
    runtime = Runtime(app_settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        runtime.worker_task = asyncio.create_task(runtime.engine.worker_loop())
        try:
            yield
        finally:
            runtime.engine.stop()
            if runtime.worker_task:
                await runtime.worker_task

    app = FastAPI(
        title="Multi-Agent Ops Automation System",
        version="1.0.0",
        lifespan=lifespan,
    )
    app.state.runtime = runtime

    @app.get("/health")
    def health() -> Dict[str, Any]:
        return {"ok": True, "service": "multi-agent-ops"}

    @app.get("/architecture")
    def architecture() -> Dict[str, Any]:
        agent_names = [agent["name"] for agent in runtime.agent_registry.list_agents()]
        return architecture_payload(agent_names)

    @app.get("/agents")
    def list_agents() -> List[Dict[str, str]]:
        return runtime.agent_registry.list_agents()

    @app.get("/tools")
    def list_tools() -> List[Dict[str, str]]:
        return runtime.tool_registry.list_tools()

    @app.post("/workflows")
    def create_workflow(request: WorkflowCreateRequest) -> Dict[str, str]:
        try:
            workflow_id = runtime.store.create_workflow(request)
            return {"workflow_id": workflow_id}
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/workflows")
    def list_workflows() -> List[WorkflowResponse]:
        return runtime.store.list_workflows()

    @app.get("/workflows/{workflow_id}")
    def get_workflow(workflow_id: str) -> WorkflowResponse:
        try:
            return runtime.store.get_workflow(workflow_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Workflow not found") from exc

    @app.get("/workflows/{workflow_id}/tasks")
    def get_tasks(workflow_id: str):
        try:
            runtime.store.get_workflow(workflow_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Workflow not found") from exc
        return runtime.store.get_tasks(workflow_id)

    @app.post("/workflows/{workflow_id}/tasks/{task_id}/approval")
    def approve_task(workflow_id: str, task_id: str, request: ApprovalRequest) -> Dict[str, Any]:
        try:
            runtime.engine.approve_task(workflow_id, task_id, request.approved, request.comment)
            return {"ok": True, "approved": request.approved}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Workflow or task not found") from exc
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @app.get("/workflows/{workflow_id}/events")
    def get_workflow_events(workflow_id: str) -> List[Dict[str, Any]]:
        try:
            runtime.store.get_workflow(workflow_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail="Workflow not found") from exc
        return runtime.store.get_events(workflow_id)

    @app.get("/events")
    def get_recent_events() -> List[Dict[str, Any]]:
        return runtime.store.get_events()

    @app.post("/demo/workflow")
    def create_demo_workflow() -> Dict[str, str]:
        request = WorkflowCreateRequest(
            name="demo_ops_workflow",
            objective="Check service health, analyze incident risk, request approval, notify operator, and create ticket if needed.",
            tasks=[
                TaskSpec(
                    id="health_check",
                    agent="monitoring_agent",
                    description="Check service health metrics",
                    tool="check_service_health",
                    input={
                        "services": ["api", "worker", "database", "cache"],
                        "forced_status": "degraded",
                    },
                ),
                TaskSpec(
                    id="incident_summary",
                    agent="analysis_agent",
                    description="Summarize incident risk from health check output",
                    depends_on=["health_check"],
                    tool="summarize_incidents",
                ),
                TaskSpec(
                    id="approval",
                    agent="human_approval_agent",
                    description="Human approval before notification and ticket creation",
                    depends_on=["incident_summary"],
                    requires_approval=True,
                    condition=TaskCondition(
                        source_task="incident_summary",
                        path="severity",
                        operator="not_equals",
                        value="normal",
                    ),
                ),
                TaskSpec(
                    id="notify",
                    agent="notification_agent",
                    description="Notify operator",
                    depends_on=["approval"],
                    tool="send_notification",
                    input={"channel": "console"},
                ),
                TaskSpec(
                    id="ticket",
                    agent="ticket_agent",
                    description="Create incident ticket",
                    depends_on=["approval"],
                    tool="create_ticket",
                ),
            ],
        )
        workflow_id = runtime.store.create_workflow(request)
        return {"workflow_id": workflow_id}

    return app


app = create_app()


if __name__ == "__main__":
    uvicorn.run(app, host=settings.host, port=settings.port, reload=False)

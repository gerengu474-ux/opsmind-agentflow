from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from multi_agent_ops.agents import build_default_agents
from multi_agent_ops.config import Settings
from multi_agent_ops.engine import WorkflowEngine
from multi_agent_ops.models import TaskCondition, TaskSpec, WorkflowCreateRequest, WorkflowStatus
from multi_agent_ops.store import Store
from multi_agent_ops.tools import build_default_tools


async def main() -> None:
    with tempfile.TemporaryDirectory() as tmpdir:
        settings = Settings(db_path=Path(tmpdir) / "test.sqlite3", poll_interval_seconds=0.01, max_retries=1)
        store = Store(settings.db_path)
        tools = build_default_tools()
        agents = build_default_agents(tools)
        engine = WorkflowEngine(store, agents, settings)

        workflow = WorkflowCreateRequest(
            name="smoke_test",
            objective="Run a complete workflow with approval.",
            tasks=[
                TaskSpec(
                    id="health_check",
                    agent="monitoring_agent",
                    description="Check services",
                    tool="check_service_health",
                    input={"services": ["api"], "forced_status": "degraded"},
                ),
                TaskSpec(
                    id="incident_summary",
                    agent="analysis_agent",
                    description="Summarize incidents",
                    depends_on=["health_check"],
                    tool="summarize_incidents",
                ),
                TaskSpec(
                    id="approval",
                    agent="human_approval_agent",
                    description="Approve notification",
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
                ),
            ],
        )

        workflow_id = store.create_workflow(workflow)
        for _ in range(5):
            await engine.progress_workflow(workflow_id)

        approval = store.get_task(workflow_id, "approval")
        assert approval.status.value == "waiting_approval", approval.status

        engine.approve_task(workflow_id, "approval", True, "approved by smoke test")
        for _ in range(5):
            await engine.progress_workflow(workflow_id)

        result = store.get_workflow(workflow_id)
        assert result.status == WorkflowStatus.COMPLETED, result.status
        print("SMOKE TEST PASSED")


if __name__ == "__main__":
    asyncio.run(main())

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any, Dict, List

from .models import TaskResponse
from .tools import ToolRegistry


@dataclass(frozen=True)
class AgentResult:
    output: Dict[str, Any]
    message: str


class BaseAgent:
    def __init__(self, name: str, role: str, tool_registry: ToolRegistry):
        self.name = name
        self.role = role
        self.tool_registry = tool_registry

    async def run(self, task: TaskResponse, context: Dict[str, Any]) -> AgentResult:
        raise NotImplementedError


class ToolUsingAgent(BaseAgent):
    async def run(self, task: TaskResponse, context: Dict[str, Any]) -> AgentResult:
        await asyncio.sleep(0)
        if not task.tool:
            return AgentResult(
                output={"note": "No tool specified; task marked complete by agent."},
                message=f"{self.name} completed task without external tool.",
            )
        output = self.tool_registry.call(task.tool, task.input, context)
        return AgentResult(
            output=output,
            message=f"{self.name} executed tool {task.tool}.",
        )


class HumanApprovalAgent(BaseAgent):
    async def run(self, task: TaskResponse, context: Dict[str, Any]) -> AgentResult:
        return AgentResult(
            output={"approval_required": True},
            message="Waiting for human approval.",
        )


class PlannerAgent(BaseAgent):
    """Minimal planner hook.

    This MVP accepts an explicit workflow DAG. In production this agent can use
    an LLM to convert natural language objectives into a validated TaskSpec DAG.
    """

    async def run(self, task: TaskResponse, context: Dict[str, Any]) -> AgentResult:
        return AgentResult(
            output={"plan": "Use explicit workflow DAG from request."},
            message="Planner accepted explicit workflow plan.",
        )


class AgentRegistry:
    def __init__(self, tool_registry: ToolRegistry):
        self.agents: Dict[str, BaseAgent] = {}
        self.tool_registry = tool_registry

    def register(self, agent: BaseAgent) -> None:
        self.agents[agent.name] = agent

    def get(self, name: str) -> BaseAgent:
        if name not in self.agents:
            self.register(ToolUsingAgent(name, "generic tool execution agent", self.tool_registry))
        return self.agents[name]

    def list_agents(self) -> List[Dict[str, str]]:
        return [{"name": a.name, "role": a.role} for a in self.agents.values()]


def build_default_agents(tool_registry: ToolRegistry) -> AgentRegistry:
    registry = AgentRegistry(tool_registry)
    registry.register(PlannerAgent("planner_agent", "Create or validate operation workflow plans", tool_registry))
    registry.register(ToolUsingAgent("monitoring_agent", "Observe services and collect health signals", tool_registry))
    registry.register(ToolUsingAgent("analysis_agent", "Analyze operational data and detect incidents", tool_registry))
    registry.register(ToolUsingAgent("notification_agent", "Notify humans or downstream systems", tool_registry))
    registry.register(ToolUsingAgent("ticket_agent", "Create or update incident tickets", tool_registry))
    registry.register(ToolUsingAgent("shell_agent", "Run restricted operational commands", tool_registry))
    registry.register(HumanApprovalAgent("human_approval_agent", "Pause workflow until human approval", tool_registry))
    return registry

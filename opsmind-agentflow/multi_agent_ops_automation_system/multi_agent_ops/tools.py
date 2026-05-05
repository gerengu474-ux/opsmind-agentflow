from __future__ import annotations

import logging
import random
import time
from dataclasses import dataclass
from typing import Any, Callable, Dict, List

logger = logging.getLogger("multi-agent-ops")

ToolFunction = Callable[[Dict[str, Any], Dict[str, Any]], Dict[str, Any]]


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    fn: ToolFunction


class ToolRegistry:
    def __init__(self):
        self.tools: Dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self.tools[tool.name] = tool

    def call(self, name: str, task_input: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
        if name not in self.tools:
            raise KeyError(f"Unknown tool: {name}")
        return self.tools[name].fn(task_input, context)

    def list_tools(self) -> List[Dict[str, str]]:
        return [{"name": t.name, "description": t.description} for t in self.tools.values()]


def check_service_health(task_input: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    services = task_input.get("services") or ["api", "worker", "database", "cache"]
    forced_status = task_input.get("forced_status")
    result = []
    for service in services:
        latency_ms = int(task_input.get("latency_ms", random.randint(20, 600)))
        error_rate = float(task_input.get("error_rate", round(random.random() * 0.08, 4)))
        status = forced_status or "healthy"
        if not forced_status and (latency_ms > 400 or error_rate > 0.05):
            status = "degraded"
        result.append(
            {
                "service": service,
                "status": status,
                "latency_ms": latency_ms,
                "error_rate": error_rate,
            }
        )
    return {"services": result}


def summarize_incidents(task_input: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    previous_outputs = context.get("previous_outputs", {})
    health = previous_outputs.get("health_check", {})
    services = health.get("services", [])
    degraded = [s for s in services if s.get("status") != "healthy"]
    if not degraded:
        severity = "normal"
        summary = "All monitored services are healthy."
    else:
        severity = "warning" if len(degraded) <= 2 else "critical"
        names = ", ".join(s["service"] for s in degraded)
        summary = f"Detected degraded services: {names}. Investigation recommended."
    return {
        "severity": severity,
        "summary": summary,
        "degraded_services": degraded,
    }


def send_notification(task_input: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    previous_outputs = context.get("previous_outputs", {})
    message = task_input.get("message")
    if not message:
        incident = previous_outputs.get("incident_summary", {})
        message = incident.get("summary", "Operations workflow completed.")
    channel = task_input.get("channel", "console")
    logger.info("NOTIFICATION [%s]: %s", channel, message)
    return {"sent": True, "channel": channel, "message": message}


def create_ticket(task_input: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    previous_outputs = context.get("previous_outputs", {})
    incident = previous_outputs.get("incident_summary", {})
    title = task_input.get("title") or incident.get("summary") or "Ops automation ticket"
    ticket_id = "OPS-" + str(random.randint(10000, 99999))
    return {
        "ticket_id": ticket_id,
        "title": title,
        "status": "created",
        "url": f"https://ticket.local/{ticket_id}",
    }


def run_shell_safe(task_input: Dict[str, Any], context: Dict[str, Any]) -> Dict[str, Any]:
    """Demo-only shell tool.

    Production replacement should use a sandbox, command allowlist,
    execution timeout, network policy, filesystem policy, and full audit logs.
    """

    command = task_input.get("command")
    allowlist = {
        "date": lambda: time.ctime(),
        "uptime": lambda: "demo uptime: 12 days, 4 hours",
        "disk": lambda: "demo disk: 68% used",
    }
    if command not in allowlist:
        raise PermissionError(f"Command not allowed: {command}")
    return {"command": command, "stdout": allowlist[command]()}


def build_default_tools() -> ToolRegistry:
    registry = ToolRegistry()
    registry.register(Tool("check_service_health", "Check health of configured services", check_service_health))
    registry.register(Tool("summarize_incidents", "Summarize incident risk from health check output", summarize_incidents))
    registry.register(Tool("send_notification", "Send notification to an operator channel", send_notification))
    registry.register(Tool("create_ticket", "Create an incident ticket", create_ticket))
    registry.register(Tool("run_shell_safe", "Run a tiny allowlisted command", run_shell_safe))
    return registry

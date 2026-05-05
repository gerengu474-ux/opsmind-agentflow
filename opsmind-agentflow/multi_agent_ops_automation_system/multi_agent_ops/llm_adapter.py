from __future__ import annotations

from typing import Any, Dict


class LLMAdapter:
    """Provider-neutral LLM extension point.

    Replace these methods with your real model provider call. Suggested usage:
    - planner_agent converts a natural language objective into a TaskSpec DAG.
    - analysis_agent creates richer incident summaries.
    - notification_agent rewrites messages for different channels.

    Always validate model outputs with pydantic models before execution.
    """

    def complete_text(self, system: str, user: str) -> str:
        return "LLM adapter is not configured."

    def complete_json(self, system: str, user: str, schema: Dict[str, Any]) -> Dict[str, Any]:
        return {"error": "LLM adapter is not configured."}

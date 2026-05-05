from __future__ import annotations

from typing import Any, Dict, List


def architecture_payload(agent_names: List[str]) -> Dict[str, Any]:
    return {
        "project_name": "Multi-Agent Collaborative Operations Automation System",
        "core_pain_points": [
            "运营任务分散在监控、分析、通知、工单、审批、命令执行等多个系统中，人工串联成本高。",
            "传统自动化脚本通常是线性流程，难以处理长链依赖、复杂编排、失败重试与长期运行任务。",
            "人工在不同工具之间复制上下文，容易遗漏信息，也难以追溯决策来源。",
            "完全自动化存在误操作风险，敏感动作需要人工审批门禁。",
            "运营自动化需要可观测性：状态追踪、事件日志、错误记录、重试次数和持久化记忆。",
            "单一 Agent 很难稳定覆盖端到端运营流程，需要按职责拆分为多个专业 Agent。",
        ],
        "core_logic_flow": [
            "外部系统或用户通过 POST /workflows 创建工作流，也可以通过 POST /demo/workflow 创建演示流程。",
            "系统将工作流表示为 DAG，每个任务声明 agent、tool、input、depends_on、condition 和 requires_approval。",
            "后台 worker 持续扫描 pending、running、waiting_approval 状态的工作流。",
            "任务只有在上游依赖完成后才会进入可运行状态，从而支持长链逻辑推理。",
            "执行前系统构建共享上下文，包括工作流信息、当前任务、上游任务输出和持久化 memory。",
            "指定 Agent 接收任务：工具型 Agent 调用工具，人审 Agent 暂停流程等待审批。",
            "任务输出写入 SQLite，并作为 downstream Agent 的上下文输入。",
            "若任务配置了 condition，系统会基于上游输出判断是否执行；条件不满足则跳过。",
            "失败任务按 MAX_RETRIES 自动重试，超过次数后工作流失败。",
            "全部任务完成或跳过后，工作流进入 completed；任一任务最终失败或审批拒绝则进入 failed。",
        ],
        "long_chain_reasoning": {
            "included": True,
            "mechanism": "通过 DAG 依赖、中间结果持久化、条件节点和共享上下文实现显式长链逻辑推理。",
            "note": "当前 MVP 使用规则和结构化上下文驱动推理；可通过 LLMAdapter 接入大模型规划、总结和决策。",
        },
        "multi_agent_collaboration": {
            "included": True,
            "mechanism": "不同职责的 Agent 通过任务输出、共享上下文、memory 和事件日志间接协同。",
            "agents": agent_names,
        },
        "safety_design": [
            "敏感步骤可配置 requires_approval，审批前流程暂停。",
            "shell 工具默认只允许极小命令白名单。",
            "所有关键动作写入事件日志，便于审计。",
            "任务失败后有限重试，避免无限循环。",
        ],
    }

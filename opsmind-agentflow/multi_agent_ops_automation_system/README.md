# 多 Agent 协同运营自动化系统

这是一个可直接运行的多 Agent 协同运营自动化系统 MVP，面向服务巡检、告警分析、人工审批、通知、工单创建、受控命令执行等运营自动化场景。

## 1. 项目解决的核心痛点

1. **运营任务分散**：监控、分析、通知、工单、审批、命令执行常常分散在不同系统中，人工串联成本高。
2. **线性脚本能力不足**：传统脚本适合单步或短流程，难以处理长链依赖、条件分支、失败重试和长期运行任务。
3. **上下文传递困难**：人工在系统之间复制信息容易遗漏，且难以追溯每一步判断来源。
4. **全自动操作风险高**：通知、修复、命令执行等敏感动作需要人工审批门禁。
5. **缺少审计与可观测性**：运营自动化需要记录工作流状态、任务状态、错误、重试、事件日志和历史记忆。
6. **单 Agent 不够可靠**：端到端运营任务涉及多个专业职责，应该拆分为 Planner、Monitoring、Analysis、Notification、Ticket、Shell、Human Approval 等 Agent。

## 2. 核心逻辑流

系统包含长链逻辑推理和多 Agent 协同。

完整流程如下：

1. 用户或外部系统通过 `POST /workflows` 创建工作流。
2. 工作流被表示为 DAG，每个任务声明：
   - `agent`
   - `tool`
   - `input`
   - `depends_on`
   - `condition`
   - `requires_approval`
3. 后台 worker 持续扫描待运行工作流。
4. 任务只有在上游依赖完成后才会运行。
5. 系统为任务构建共享上下文：工作流信息、当前任务信息、上游任务输出、持久化 memory。
6. 指定 Agent 执行任务：
   - 工具型 Agent 调用工具。
   - 人审 Agent 暂停流程等待审批。
7. 任务输出写入 SQLite，并进入下游任务上下文。
8. 条件节点根据上游输出决定是否执行。
9. 失败任务自动重试，超过次数后工作流失败。
10. 全部任务完成或跳过后，工作流完成。

## 3. 是否包含长链逻辑推理

包含。

实现机制：

- DAG 依赖：任务之间可以形成多步长链。
- 中间结果持久化：每个任务输出都会写入数据库。
- 共享上下文：下游 Agent 可读取上游 Agent 输出。
- 条件节点：根据上游结果决定是否继续执行。
- LLMAdapter 扩展点：可接入大模型做规划、总结、决策。

## 4. 是否包含多 Agent 协同

包含。

默认 Agent：

- `planner_agent`：规划或校验工作流。
- `monitoring_agent`：服务状态巡检。
- `analysis_agent`：分析告警与事故风险。
- `notification_agent`：发送通知。
- `ticket_agent`：创建工单。
- `shell_agent`：执行受控命令。
- `human_approval_agent`：人工审批门禁。

Agent 通过共享上下文、任务输出、memory 和事件日志进行协同。

## 5. 安装

### 方式 A：本地安装

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Windows：

```bat
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 方式 B：Docker

```bash
docker build -t multi-agent-ops .
docker run -p 8000:8000 multi-agent-ops
```

## 6. 启动

Linux / macOS：

```bash
./run.sh
```

Windows：

```bat
run.bat
```

也可以直接运行：

```bash
python -m multi_agent_ops.main
```

启动后打开：

```text
http://127.0.0.1:8000/docs
```

## 7. 快速体验

创建演示工作流：

```bash
curl -X POST http://127.0.0.1:8000/demo/workflow
```

查看工作流列表：

```bash
curl http://127.0.0.1:8000/workflows
```

查看任务：

```bash
curl http://127.0.0.1:8000/workflows/{workflow_id}/tasks
```

当任务停在 `waiting_approval` 时，审批通过：

```bash
curl -X POST http://127.0.0.1:8000/workflows/{workflow_id}/tasks/approval/approval \
  -H "Content-Type: application/json" \
  -d '{"approved": true, "comment": "同意继续执行"}'
```

注意：这里第一个 `approval` 是任务 ID，第二个 `approval` 是接口路径。
如果你的任务 ID 不是 `approval`，路径应为：

```text
/workflows/{workflow_id}/tasks/{task_id}/approval
```

查看事件日志：

```bash
curl http://127.0.0.1:8000/workflows/{workflow_id}/events
```

查看架构说明：

```bash
curl http://127.0.0.1:8000/architecture
```

## 8. 用 JSON 创建自定义工作流

```bash
curl -X POST http://127.0.0.1:8000/workflows \
  -H "Content-Type: application/json" \
  -d @examples/demo_workflow.json
```

## 9. 运行自检

```bash
python scripts/smoke_test.py
```

若安装了 pytest：

```bash
pytest
```

## 10. 生产化建议

当前项目是完整 MVP。生产化可继续补充：

- Redis / Celery / Dramatiq 任务队列
- PostgreSQL 替换 SQLite
- RBAC 权限控制
- 真实通知通道：Slack、飞书、钉钉、邮件、短信
- 真实工单系统：Jira、Linear、ServiceNow
- Prometheus / OpenTelemetry 监控
- 命令执行沙箱和审计
- LLMAdapter 接入真实大模型
- 前端控制台
- Webhook 触发器
- 多租户隔离

## 11. 本次已修正的问题

相较于单文件初版，本安装包做了这些修正：

1. 拆分为标准 Python 包结构，便于维护和扩展。
2. 修正启动方式，避免直接运行时二次导入模块。
3. 使用 FastAPI lifespan 替代旧式 startup/shutdown 事件。
4. 增加条件节点 `condition`，支持基于上游输出的条件执行。
5. 增加跳过状态 `skipped`，避免条件不满足时流程卡住。
6. 增加 `/architecture` 接口，直接返回核心痛点、核心逻辑流、长链推理和多 Agent 协同说明。
7. 增加 smoke test 和 validation tests。
8. 增加 Dockerfile、运行脚本、示例工作流和环境变量示例。

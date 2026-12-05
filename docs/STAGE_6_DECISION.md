# Stage 6 决策：先补基础设施，不急着产品化

> 实施状态：三件基础设施已在 Stage 7 落地，见 `STAGE_7_REPORT.md`。

## 决策

**现在不做 Java 控制面、计费、配额、前端。**

先补三件从 DSH 对照里得出来的基础设施：

1. `session.jsonl`：durable session log，支持恢复/回放/审计。
2. `goal` + `todos`：一句话目标 + 内部 2～5 条任务，不自动 continuation。
3. `compaction`：阈值触发旧历史摘要，保留最近窗口。

## 理由

- 当前多轮对话质量已经可用，但状态还在内存/结果快照里；一旦断线或重启，无法恢复。
- 复杂题仍会散查；goal/todo 能让主 Agent 有工作台，而不是每次都重新想。
- 长对话迟早会撞上下文；先做轻量 compaction，比先做 Java 计费更直接。
- 现在做 Java/前端，会把一个还在迭代的 agent 行为包装成“稳定服务”，返工成本高。

## 产品化边界

- 仍然是**一个 Python 领域 harness**，不是通用平台。
- 不做 Cordis/插件树、不做 subagent tree、不做自动 goal rounds。
- 需要多用户时，先做薄 FastAPI + SSE + session log + usage，不先上 Java。
- Java 控制面只在“计费/配额/多租户”成为真实需求时再做。

## 下一步（按顺序）

1. `bookfriend/session.py`：append-only JSONL，记录 turn/user/assistant/tool/goal/todo/summary。
2. 给 `dialogue` / `challenges` 注入 `goal` 和 `todos`。
3. 加 `compaction`：prompt 预算 60%～70% 触发，summary + 最近 6 轮。
4. 重跑三组 dialogue + 四类 challenge，确认质量/延迟不降。
5. 再决定是否做薄 API/SSE。

## 验收

- 每次对话可恢复：从 `session.jsonl` 重建最近对话与 goal/todo。
- 复杂题工具调用不增加，质量不降。
- 长对话不撞上下文。
- 仍然没有 Java/前端/插件平台。

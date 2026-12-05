# ARCHITECTURE — AI 书友平台（草案 v0.1）

> 草案，不是教条。先画边界，再写代码。

## 1. 总览

```
Browser / Web
    │  HTTPS · SSE
    ▼
Java 控制面（Spring Boot 3 / Java 21）
    ├─ Auth / Session / API Key
    ├─ Quota：预扣 + 结算
    ├─ Metering：usage_event
    ├─ Ledger：不可变账本
    ├─ Rate limit：用户 / Key / IP
    ├─ SSE proxy
    └─ Audit / Trace
    │  HTTP · JSON · SSE
    ▼
Python Agent 服务（FastAPI）
    ├─ Agent loop：JSON action 或原生 tool calling
    ├─ Tools：search / read / stats / cite / verify_entity
    ├─ Modes：查证 / 讨论
    ├─ Session：摘要 + 最近消息 + 用户偏好
    └─ Eval hooks
    │
    ├── Postgres：用户、会话、消息、用量、账本
    ├── Redis：限流、配额、缓存、锁
    ├── MQ：usage_event（MVP 可用 Redis Stream）
    └── 对象存储：书籍文件、日志
```

## 2. 两个平面

### Java 控制面（Spring Boot 3 / Java 21）

- 认证：JWT / session；API Key 哈希存储。
- 配额：Redis Lua 原子预扣 + Postgres reservation。
- 计量：`usage_event`（request_id, user_id, model, tokens, tool_calls, latency, cost）。
- 账本：`ledger_entry` 不可变，幂等键唯一。
- 限流：用户 / API Key / IP 令牌桶。
- 流式：SSE 代理，透传 Python 的 token 流。
- 审计：谁在什么时候调了什么。
- 可观测：Micrometer + OpenTelemetry。

### Python 数据面（FastAPI）

- Agent loop：JSON action 或原生 tool calling，二选一，别混。
- Tools：`search / read / stats / cite / verify_entity`。
- Modes：查证（必须引用）/ 讨论（主观标签 + 正反证据）。
- Session：对话摘要 + 最近消息 + 用户偏好。
- Eval hooks：记录引用、实体绑定、token、延迟。
- 模型客户端：超时、重试、熔断（也可由 Java 侧统一做）。

## 3. 关键链路

### 提问

```
Client → Java（auth / quota / rate limit）
       → Python（agent） → 模型 / 工具
       → SSE → Client
同时：usage_event → MQ → 计量 / 账本
```

### 配额

1. **预扣**：按 max_tokens 估算 → Redis DECRBY + DB reservation。
2. **调用**：记录实际 prompt/completion tokens。
3. **结算**：actual ≤ reserved → 释放差额；actual > reserved → 补扣/限额。
4. **失败**：释放或按实际补偿。
5. **对账**：每日 Redis / DB / ledger 三方对账。

### 流式断连

- 客户端断开：Python 继续到安全点或取消；已生成 token 计费。
- Java 记录 partial usage；写 ledger；返回可重试标记。
- 幂等键防止重试重复扣费。

## 4. 数据模型（最小）

```sql
users(id, email, password_hash, created_at)
sessions(id, user_id, book_id, title, created_at)
messages(id, session_id, role, content, citations_json, created_at)

quota_reservations(
  id, request_id, user_id, reserved_tokens, status, expires_at
)

usage_events(
  id, request_id, user_id, model,
  prompt_tokens, completion_tokens, tool_calls,
  latency_ms, cost, created_at
)

ledger_entries(
  id, user_id, request_id, type, amount,
  balance_after, idempotency_key, created_at
)

api_keys(id, user_id, key_hash, name, last_used_at)
```

索引 / 分区：

- `usage_events` 按月分区；`request_id` 唯一。
- `ledger_entries` 按 `user_id + created_at` 索引；`idempotency_key` 唯一。

## 5. 契约

- Header：`X-Request-Id`、`X-Trace-Id`、`Idempotency-Key`。
- 错误码：`QUOTA_EXCEEDED / RATE_LIMITED / MODEL_TIMEOUT / UPSTREAM_ERROR`。
- SSE event：`metadata / delta / tool_call / citation / usage / done / error`。
- Python 只信任 Java 传来的 `user_id/request_id`，不直接暴露公网。

## 6. 可观测性

- Metrics：QPS、p95/p99、tokens/s、cost/request、quota_reject、ledger_drift、model_error。
- Traces：Java → Python → model/tool 全链路。
- Logs：结构化 JSON；敏感字段脱敏。
- Dashboard：用量、成本、错误、延迟。

## 7. 部署

MVP：Docker Compose

- `web`、`java-api`、`python-agent`、`postgres`、`redis`、`mq`、`nginx`。
- 一本书的语料只读挂载。
- 备份 Postgres；日志轮转。

后续：K8s 可选。不要为了简历硬上 K8s；先把压测和可观测做扎实。

## 8. 关键 ADR

1. **为什么 Java + Python**：控制面/数据面边界；不引入 Go。
2. **为什么不自研通用 harness**：通用 loop 用现成 SDK；自研的是工具、配额、计量、评测。
3. **为什么 credits + mock payment**：展示账本/幂等/对账，不碰支付合规。
4. **为什么 reservation + settlement**：流式场景无法事前知道 token；预扣防超支，结算保准确。
5. **为什么 SSE**：浏览器友好、实现简单；WebSocket 作为后续可选。

## 9. 面试可讲的三件事

1. **配额并发**：Redis 预扣 + DB reservation + 对账，如何防超扣/少扣。
2. **流式计量**：断连、超时、重试下的计费与幂等。
3. **引用/实体校验**：南帝的一阳指被绑到王重阳，如何用 verifier 抓住。

## 10. 不做

- 通用 harness / 插件市场
- 真实支付 / 发票
- 多租户 / 复杂 RBAC
- 小程序 / App（第一版）
- 向量库 / 全量 wiki 入库

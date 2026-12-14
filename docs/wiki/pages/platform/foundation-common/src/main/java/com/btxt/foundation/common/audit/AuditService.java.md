# platform/foundation-common/src/main/java/com/btxt/foundation/common/audit/AuditService.java

- sha256: a1ddc84521fda81a2fb1df1a9331bf63550fc2781a916a8cbb4f09736a518c0a
- category: code
- loc: 35
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

审计写入的门面：把调用方的业务动作（actor、action、target、detail）补齐请求 id 与时间戳后落库，请求 id 取自当前 HTTP 请求头 `X-Request-Id`，非 Web 线程则为 null。

## 关键实现

- 声明（L10-L14）：`@Service`，字段为 `AuditMapper` 与注入的 `Clock`。
- `append`（L21-L25）：六个入参原样透传，追加 `requestId()` 与 `LocalDateTime.now(clock)` 后调用 `audit.insert(...)`。
- `requestId()`（L27-L34）：`RequestContextHolder.getRequestAttributes()` 必须是 `ServletRequestAttributes`（L29）。
- 兜底规则（L30-L31）：头缺失、空白或长度大于 64 一律返回 null，否则原样返回。
- 非 Web 上下文（L33）：返回 null，不抛异常。

## 依赖与契约

依赖 `AuditMapper.insert(actorType, actorId, action, targetType, targetId, requestId, detailJson, now)`，对应表 `common_audit`（`ip_hash/before_hash/after_hash` 在该 insert 中被写为 NULL）。`Clock` 由 Spring 容器提供，保证时间可注入。调用方为 `FlashSaleService`、`PaymentService`、`RefundService` 等。

## 风险与边界

- 本方法不捕获异常：审计插入失败会沿业务调用链抛回，可能回滚整笔业务操作；是否需要"审计不阻断业务"的策略在本文件未体现。
- `detail_json` 不做 JSON 合法性校验，非法内容会以普通字符串入库。
- 请求 id 长度上限 64 为静默丢弃而非截断，超长头会导致审计记录缺少关联标识。
- 定时任务等非 Web 线程的审计记录恒无 `request_id`，事后无法与请求链路关联。

# platform/scripts/replay_outbox.sh

- sha256: b321db5184af972a6c05660d2b572894eb377136908fdb77f6cd5c17505fe6eb
- category: code
- loc: 23
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

发件箱重投脚本：把 `common_outbox` 中状态为 `DEAD` 的事件批量或按 id 重置回 `NEW`，清零重试计数与下一次重试时间，并回显最近 20 条记录以便核对。

## 关键实现

- 参数校验（L5-L9）：`$1` 可选；给出时必须是纯数字（正则 `^[0-9]+$`），否则 `exit 2` 并提示 `outbox id must be numeric`——这是防 SQL 拼接注入的显式校验。
- 过滤条件（L11-L15）：有 id 时 `where="AND id = $id"`，否则空串（全量重置所有 DEAD）。
- 执行（L17-L23）：`docker compose exec -T mysql sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" foundation'` 读取 heredoc SQL。
- 重置语句（L19-L21）：`UPDATE common_outbox SET status='NEW', attempts=0, next_attempt_at=NOW(3), last_error=NULL WHERE status='DEAD' $where`。
- 回显（L22）：`SELECT id, event_type, status, attempts FROM common_outbox ORDER BY id DESC LIMIT 20`。

## 依赖与契约

依赖 compose 服务 `mysql`、库名 `foundation` 与容器内 `MYSQL_ROOT_PASSWORD`（单引号使变量在容器内展开）。状态语义来自 `V6__common.sql`（`NEW/PUBLISHED/DEAD`）与 `idx_common_outbox_pending (status, next_attempt_at)`：重置为 `NEW` 且 `next_attempt_at=NOW(3)` 后，轮询方（`btxt.outbox.poll-ms` 驱动的 `FulfillmentService`/`FlashSaleReleaseService`）会立即拾取。

## 风险与边界

- 全量模式会一次性唤醒所有 DEAD 事件，下游必须自备幂等（重置不改业务负载）。
- `attempts=0` 意味着重投次数不受限，故障事件可能造成「重投—再失败—再重投」循环。
- 只处理 `DEAD`，处于 `NEW` 但 `next_attempt_at` 被推到远期的记录不会被本脚本纠正；未发现其他显式风险。

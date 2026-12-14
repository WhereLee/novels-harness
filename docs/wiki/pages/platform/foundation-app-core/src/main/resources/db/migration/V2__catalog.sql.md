# platform/foundation-app-core/src/main/resources/db/migration/V2__catalog.sql

- sha256: 493bb123cec80cb30ae7db1ba18eb7aa4d8bb1ddba3222db1c550d4670b24887
- category: config
- loc: 51
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

目录域 Flyway 迁移：建上传件、书籍、可售商品、会话归属四张表（`cat_` 前缀），承载文件去重、书目登记、积分商品定价与 Python 会话归属映射。

## 关键实现

- `cat_uploads`（L1-L12）：`sha256 CHAR(64)`，唯一键 `uk_cat_uploads_owner_sha (owner_user_id, sha256)`（L11）实现「同一用户同内容只存一份」；`storage_key VARCHAR(255)`、`size_bytes BIGINT`、`status VARCHAR(16)`。
- `cat_books`（L14-L27）：`owner_user_id`、`title VARCHAR(200)`、`source VARCHAR(32)`、`upload_id BIGINT NOT NULL`（L19，逻辑引用 cat_uploads）、`parser_job_id VARCHAR(64)` 可空、`fingerprint CHAR(64)` 可空；索引 `idx_cat_books_owner (owner_user_id, created_at)`（L25）与 `idx_cat_books_upload`（L26）。
- `cat_products`（L29-L42）：`sku VARCHAR(64)` 唯一（L41）、`kind VARCHAR(16)`、`token_amount BIGINT`（积分额度）、`price_cents BIGINT`（分）、`status`、`version INT DEFAULT 0`（L37 乐观锁）。
- `cat_session_owners`（L44-L51）：主键 `session_id VARCHAR(64)`（L49，非自增，来自 Python 侧会话 id）、`book_id`、`user_id`，索引 `idx_cat_session_owner_user (user_id)`（L50）。

## 依赖与契约

`cat_session_owners` 是网关/核心把 Python 会话绑定到用户的契约表，`scripts/backfill_session_owners.py` 通过 `POST /internal/session-owners` 回填（主键冲突返回 409 即已归属）。`cat_products.token_amount/price_cents` 被订单快照复制（见 V4 `product_snapshot_json`），`version` 用于商品并发更新。全部表字符集与排序规则显式写成 `utf8mb4_0900_ai_ci`，与 V3 之后仅写字符集的表不同。

## 风险与边界

- `owner_user_id`、`upload_id`、`book_id` 均无外键，删除书籍不会级联清理 `cat_session_owners`，孤儿映射需人工核对。
- `session_id` 最长 64 字符，Python 侧 id 形态变化（如加前缀）会直接插入失败。
- 上传去重键含 owner，跨用户不共享存储；未发现其他显式风险。

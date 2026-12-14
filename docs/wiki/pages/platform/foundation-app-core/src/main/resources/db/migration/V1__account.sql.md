# platform/foundation-app-core/src/main/resources/db/migration/V1__account.sql

- sha256: 566d5fbd1e7f1c6a388a26a48aa7c8baf9b0a4f53e6acc887311c6ee20dbb849
- category: config
- loc: 31
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

账号域首个 Flyway 迁移：建 `acct_users`（账号主表）与 `acct_refresh_tokens`（刷新令牌家族表）两张 InnoDB 表，字符集 utf8mb4、排序规则 `utf8mb4_0900_ai_ci`。

## 关键实现

- `acct_users`（L1-L14）：自增主键；`username VARCHAR(64)` 唯一键 `uk_acct_users_username`（L13）；`password_hash VARCHAR(100)`（BCrypt 60 字符可容纳）；`role`/`status` 各 `VARCHAR(16)`（不用 ENUM，扩展无需 DDL）；`must_change_password TINYINT(1) DEFAULT 0`（L8）；`last_login_at` 可空，`created_at`/`updated_at` 均 `DATETIME(3)` 非空（L9-L11）。
- `acct_refresh_tokens`（L16-L31）：主键 `id CHAR(36)`（UUID 形态）；`family_id CHAR(36)` 用于令牌轮换家族（L19）；`token_hash CHAR(64)` 唯一（L20、L28）——库内只存散列；`expires_at` 非空、`revoked_at`/`replaced_by` 可空（L21-L23）构成轮换链；`ua_hash`/`ip_hash CHAR(64)` 可空（L24-L25，隐私散列）。
- 索引（L29-L30）：`idx_acct_refresh_user (user_id)`、`idx_acct_refresh_family (family_id)`。

## 依赖与契约

`cat_books`/`wlt_accounts`/`ord_orders` 等表以 `user_id` 逻辑引用本表，但全库无外键约束（本文件亦未建 FK）。表结构对应 account 模块的 mapper；`token_hash` 的唯一约束是刷新令牌不可重复入库的最终防线，`family_id` + `replaced_by` 的轮换语义要求应用在撤销整族时按 `family_id` 更新。

## 风险与边界

- `id CHAR(36)` 由应用生成，若上层改用其他长度 UUID 形式（如带 urn 前缀）会截断或报错。
- 无 `ON UPDATE` 时间戳与触发器，`updated_at` 全靠应用写入，漏写不会报错。
- `ua_hash`/`ip_hash` 可空，若上层要求全量审计需另加约束；未发现其他显式风险。

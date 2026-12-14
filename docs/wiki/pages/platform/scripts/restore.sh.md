# platform/scripts/restore.sh

- sha256: bae54f019890c81ade171f67f1d8ecfc615a83dfeca4908c8a4e6d6f44e563f6
- category: code
- loc: 30
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

恢复脚本：把 `foundation.sql.gz` 灌回 MySQL，并在备份目录存在 `uploads.tar.gz`/`python-data.tar.gz` 时把对应 Docker 卷恢复到当前 compose 项目；文件头声明恢复后必须跑对账/不变量校验才算通过。

## 关键实现

- 参数（L7-L10）：`$1` 为转储文件（必填，缺失则打印 usage 退出），`$2` 为 compose 服务名（默认 `mysql`）；`$dir` 取转储所在目录，项目名 `${BTXT_COMPOSE_PROJECT:-btxt-foundation}`。
- 数据库恢复（L12-L13）：`gunzip -c "$dump" | docker compose exec -T "$service" sh -c 'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" foundation'`，库名硬编码 `foundation`。
- 卷恢复函数（L15-L25）：先 `docker volume create`，再用 `alpine:3.20` 以 `tar xzf` 解到 `/data`；归档不存在时打印 skip（L22-L24）。
- 调用（L27-L28）：依次恢复 `${project}_uploads` 与 `${project}_python-data`。
- 收尾提示（L30）：输出「run reconciliation before declaring success」，对账并非脚本自动执行。

## 依赖与契约

与 backup.sh 的产物布局严格对称：转储尾部 `/foundation.sql.gz` 与同目录卷归档；卷名规则与 compose 项目名一致。`$2` 允许把恢复指向任意 mysql 服务（文件头 L3 提到可指向临时实例做演练），这也是唯一支持「恢复演练」的入口。恢复正确性以 `recon_reports` 的对账结论（V9）为验收标准。

## 风险与边界

- 直接覆盖目标库的 `foundation` schema，无「先备份现状」动作，误执行即数据丢失。
- 卷恢复不清理目标卷已有文件（只有 `tar xzf` 覆盖/追加），残留旧文件不会被删除。
- 无 `--single-transaction` 之类导入期约束，恢复期间应用若在线写入会造成不一致；未发现其他显式风险。

# platform/scripts/restore.sh

- sha256: 3a4cf993de285f0f610ab438a81b842ac9ec5b758bafdcbd15b07ab0cc9acfda
- category: code
- loc: 47
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

恢复脚本：把 `foundation.sql.gz` 灌回 MySQL，并在备份目录存在 `uploads.tar.gz`/`python-data.tar.gz` 时把对应 Docker 卷恢复到当前 compose 项目；V2-D10 起恢复前先把目标库当前状态做一次安全 dump（pre-restore），避免误覆盖不可回退。文件头声明演练时可指向临时 MySQL 实例，恢复后必须跑对账/不变量校验才算通过。

## 关键实现

- 参数（L7-L10）：`$1` 为转储文件（必填，缺失则打印 usage 退出），`$2` 为 compose 服务名（默认 `mysql`）；`$dir` 取转储所在目录，项目名 `${BTXT_COMPOSE_PROJECT:-btxt-foundation}`。
- 恢复前安全网（L12-L22）：时间戳 `pre-restore-<stamp>` 子目录建在转储所在目录下（L13-L15）；容器内 `sh -c` 以 `umask 077` 写临时 defaults 文件 `/tmp/.btxt-mysqldump.cnf`、`trap` 退出即删，再 `exec mysqldump --defaults-extra-file=... --single-transaction --routines --triggers foundation`（L16-L21）灌入 `$pre_out/foundation.sql.gz`；L22 打印安全 dump 路径。注释注明演练指向临时实例时同样生效。
- 数据库恢复（L24-L29）：`gunzip -c "$dump" | docker compose exec -T "$service" sh -c '...'`，mysql 客户端同样经 `/tmp/.btxt-mysql.cnf` defaults 文件取口令（L26-L28），库名硬编码 `foundation`。
- 卷恢复函数（L31-L41）：先 `docker volume create`，再用 `alpine:3.20` 以 `tar xzf` 解到 `/data`；归档不存在时打印 skip（L38-L40）。
- 调用（L43-L44）：依次恢复 `${project}_uploads` 与 `${project}_python-data`。
- 收尾提示（L46）：输出「run reconciliation before declaring success」，对账并非脚本自动执行。

## 依赖与契约

与 backup.sh 的产物布局严格对称：转储尾部 `/foundation.sql.gz` 与同目录卷归档；卷名规则与 compose 项目名一致。口令传递两处（mysqldump L16-L21、mysql L24-L29）都走 `--defaults-extra-file`，与 backup.sh 同一手法；`$2` 允许把恢复指向任意 mysql 服务（文件头 L3 提到可指向临时实例做演练），这也是唯一支持「恢复演练」的入口。恢复正确性以 `recon_reports` 的对账结论（V9）为验收标准。

## 风险与边界

- pre-restore dump 与正式恢复都在同一目录树：安全 dump 失败（`set -e`）时恢复中止，属安全方向；但 pre-restore 目录本身不受 backup.sh 的时间戳守卫保护（名字为 `pre-restore-*` 前缀，不匹配 `YYYYMMDD-HHMMSS` regex），会持续累积。
- 直接覆盖目标库的 `foundation` schema；安全 dump 只保 SQL 数据，恢复瞬间到 dump 完成之间的写入差异需靠对账发现。
- 卷恢复不清理目标卷已有文件（只有 `tar xzf` 覆盖/追加），残留旧文件不会被删除。
- 无导入期一致性约束（导入期间应用若在线写入会造成不一致）；演练指向临时实例可规避；未发现其他显式风险。

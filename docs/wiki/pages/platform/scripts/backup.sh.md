# platform/scripts/backup.sh

- sha256: 85a2892dd6aa2fe1242e3c537047d0836b6131689c275e41ad3616ba6069de84
- category: code
- loc: 38
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

备份脚本（V2-D10 最小占用版）：以 `mysqldump` 导出 `foundation` 库，并打包 uploads、python-data 两个 Docker 卷；服务器常驻仅保留 1 份备份——新备份成功后删除其它时间戳目录。文件头声明本地周拉与月度恢复演练另行执行（RPO 思想不变），迁移前临时备份照常执行。

## 关键实现

- 落盘位置（L5-L11）：先 `cd` 到脚本父目录（即 platform/），时间戳 `date +%Y%m%d-%H%M%S`（L8），目录为 `${BTXT_BACKUP_DIR:-/var/backups/btxt}/<stamp>` 并 `mkdir -p`。
- MySQL（L13-L19）：口令不进命令行（进程表不可见）——容器内 `sh -c` 以 `umask 077` 写临时 defaults 文件 `/tmp/.btxt-mysqldump.cnf`（内容为 `[client] user=root password=...`，L14-L17），`trap "rm -f ..." EXIT` 退出即删，然后 `exec mysqldump --defaults-extra-file=/tmp/.btxt-mysqldump.cnf --single-transaction --routines --triggers foundation`（L18），宿主侧管道 `gzip` 写入 `foundation.sql.gz`（L19）；`--single-transaction` 保证 InnoDB 一致性快照，含存储过程与触发器。
- 卷（L21-L30）：项目名 `${BTXT_COMPOSE_PROJECT:-btxt-foundation}`，对 `uploads`、`python-data` 两个卷用 `alpine:3.20` 以只读挂载 `tar czf` 打包；卷不存在时打印 skip 而不失败（L27-L29）。
- 常驻保留（L32-L35）：注释明确"常驻只保留最新 1 份"，`find "$backup_root" -mindepth 1 -maxdepth 1 -type d -regextype posix-extended -regex ".*/[0-9]{8}-[0-9]{6}" ! -path "$out" -exec rm -rf {} +`——只删匹配 `YYYYMMDD-HHMMSS` 时间戳模式且非本次输出目录的子目录，防止 `BTXT_BACKUP_DIR` 指错时误删无关目录。
- 收尾（L37）：`ls -lh "$out"` 列出本次产物。

## 依赖与契约

依赖 compose 服务名 `mysql` 与容器环境中的 `MYSQL_ROOT_PASSWORD`（不在宿主 shell 展开，由容器内 `sh` 展开，L14 单引号保证）；口令经 `--defaults-extra-file` 传入而非命令行。卷命名依赖 compose 项目名规则 `<project>_<volume>`，与 docker-compose.yml 的 `uploads` 卷对应。恢复侧 restore.sh 按相同目录结构寻找 `foundation.sql.gz` 与 `uploads.tar.gz`/`python-data.tar.gz`，且用同样的 defaults-extra-file 手法做 pre-restore dump。时间戳目录名模式同时是本脚本的删除守卫与 restore.sh 输出目录的命名来源，两侧必须同步维护。

## 风险与边界

- 常驻仅 1 份：备份成功即删历史，若最新归档本身损坏且无本地拉取副本，将无回退点；依赖"本地周拉 + 月度演练"的旁路流程兜底。
- 归档未加密、未做完整性校验（无 sha256 清单），备份介质泄露即数据泄露。
- 删除守卫只认时间戳模式：若未来 backup 目录名格式变化，须同步修改 L34 的 regex，否则旧格式目录会永久残留（不会误删，但失去轮换）。
- `mysqldump` 失败时 `set -euo pipefail` 中止，但 `mkdir` 已建的空时间戳目录会残留（无时间戳守卫不会被误删历史）；库名 `foundation` 硬编码，改名后脚本显式失败（compose exec 非零退出）。

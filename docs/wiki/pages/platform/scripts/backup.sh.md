# platform/scripts/backup.sh

- sha256: a176dbfa024368def99fa017fef4d508d304cef682c062c4644f7af62f8290d9
- category: code
- loc: 25
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

备份脚本：以 `mysqldump` 导出 `foundation` 库，并打包 uploads、python-data 两个 Docker 卷，保留最近 7 天归档，输出目录按时间戳命名。

## 关键实现

- 落盘位置（L2-L7）：先 `cd` 到脚本父目录（即 platform/），时间戳 `date +%Y%m%d-%H%M%S`，目录为 `${BTXT_BACKUP_DIR:-/var/backups/btxt}/<stamp>` 并 `mkdir -p`。
- MySQL（L9-L11）：`docker compose exec -T mysql sh -c 'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers foundation'`，管道 `gzip` 写入 `foundation.sql.gz`；`--single-transaction` 保证 InnoDB 一致性快照，含存储过程与触发器。
- 卷（L13-L22）：项目名 `${BTXT_COMPOSE_PROJECT:-btxt-foundation}`，对 `uploads`、`python-data` 两个卷用 `alpine:3.20` 以只读挂载 `tar czf` 打包；卷不存在时打印 skip 而不失败（L20）。
- 保留期（L24）：`find ... -mindepth 1 -maxdepth 1 -type d -mtime +7 -exec rm -rf {} +`，删除 7 天前的目录。

## 依赖与契约

依赖 compose 服务名 `mysql` 与容器环境中的 `MYSQL_ROOT_PASSWORD`（不在宿主 shell 展开，由容器内 `sh` 展开，见 L10 单引号）；卷命名依赖 compose 项目名规则 `<project>_<volume>`，与 docker-compose.yml 的 `uploads` 卷对应。恢复侧由 restore.sh 按相同目录结构寻找 `uploads.tar.gz`/`python-data.tar.gz`（restore.sh L27-L28）。

## 风险与边界

- 口令通过命令行参数传给 mysqldump（`-p"..."`），在本机进程表中可能可见。
- 归档未加密、未做完整性校验（无 sha256 清单），备份介质泄露即数据泄露。
- 保留策略用 `rm -rf` 无条件删除 7 天前目录，若 `BTXT_BACKUP_DIR` 指到含其他目录的路径会误删；库名 `foundation` 硬编码，改名后脚本静默失败（compose exec 非零退出）。

#!/usr/bin/env bash
# 备份：mysqldump 单事务 + uploads/python-data 卷打包。
# V2-D10（最小占用）：服务器常驻仅 1 份——新备份成功后删除其它时间戳目录；
# 本地周拉与月度恢复演练另行执行（RPO 思想不变）。迁移前临时备份照常执行。
set -euo pipefail
cd "$(dirname "$0")/.."

stamp=$(date +%Y%m%d-%H%M%S)
backup_root="${BTXT_BACKUP_DIR:-/var/backups/btxt}"
out="$backup_root/$stamp"
mkdir -p "$out"

# 口令不进命令行（进程表不可见）：容器内写临时 defaults 文件，退出即删。
docker compose exec -T mysql sh -c '
  umask 077
  printf "[client]\nuser=root\npassword=%s\n" "$MYSQL_ROOT_PASSWORD" > /tmp/.btxt-mysqldump.cnf
  trap "rm -f /tmp/.btxt-mysqldump.cnf" EXIT
  exec mysqldump --defaults-extra-file=/tmp/.btxt-mysqldump.cnf --single-transaction --routines --triggers foundation
' | gzip > "$out/foundation.sql.gz"

project="${BTXT_COMPOSE_PROJECT:-btxt-foundation}"
for name in uploads python-data; do
  volume="${project}_${name}"
  if docker volume inspect "$volume" >/dev/null 2>&1; then
    docker run --rm -v "$volume:/data:ro" -v "$out:/backup" alpine:3.20 \
      tar czf "/backup/${name}.tar.gz" -C /data .
  else
    echo "skip volume $name (not found)"
  fi
done

# 常驻只保留最新 1 份：仅删除时间戳目录名（YYYYMMDD-HHMMSS）模式且非本次目录，
# 防止 BTXT_BACKUP_DIR 指错时误删无关目录。
find "$backup_root" -mindepth 1 -maxdepth 1 -type d -regextype posix-extended \
  -regex ".*/[0-9]{8}-[0-9]{6}" ! -path "$out" -exec rm -rf {} +

ls -lh "$out"

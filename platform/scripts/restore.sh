#!/usr/bin/env bash
# 恢复 MySQL，并在备份目录存在 uploads/python-data 归档时恢复对应卷到当前 compose 项目。
# 演练时可指向临时 MySQL 实例，恢复后必须跑对账/不变量校验才算通过。
set -euo pipefail
cd "$(dirname "$0")/.."

dump="${1:?usage: restore.sh <foundation.sql.gz> [compose-service]}"
service="${2:-mysql}"
dir=$(dirname "$dump")
project="${BTXT_COMPOSE_PROJECT:-btxt-foundation}"

gunzip -c "$dump" | docker compose exec -T "$service" sh -c \
  'exec mysql -uroot -p"$MYSQL_ROOT_PASSWORD" foundation'

restore_volume() {
  local archive="$1" volume="$2"
  if [ -f "$archive" ]; then
    docker volume create "$volume" >/dev/null
    docker run --rm -v "$volume:/data" -v "$archive:/backup/archive.tar.gz:ro" alpine:3.20 \
      sh -c 'tar xzf /backup/archive.tar.gz -C /data'
    echo "restored volume $volume <- $archive"
  else
    echo "skip volume $volume ($archive not found)"
  fi
}

restore_volume "$dir/uploads.tar.gz" "${project}_uploads"
restore_volume "$dir/python-data.tar.gz" "${project}_python-data"

echo "restored $dump into service=$service; run reconciliation before declaring success"

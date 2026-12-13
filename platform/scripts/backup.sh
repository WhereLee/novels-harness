#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."

stamp=$(date +%Y%m%d-%H%M%S)
out="${BTXT_BACKUP_DIR:-/var/backups/btxt}/$stamp"
mkdir -p "$out"

docker compose exec -T mysql sh -c \
  'exec mysqldump -uroot -p"$MYSQL_ROOT_PASSWORD" --single-transaction --routines --triggers foundation' \
  | gzip > "$out/foundation.sql.gz"

project="${BTXT_COMPOSE_PROJECT:-btxt-foundation}"
for name in uploads python-data; do
  volume="${project}_${name}"
  if docker volume inspect "$volume" >/dev/null 2>&1; then
    docker run --rm -v "$volume:/data:ro" -v "$out:/backup" alpine:3.20 \
      tar czf "/backup/${name}.tar.gz" -C /data .
  else
    echo "skip volume $volume (not found)"
  fi
done

find "${BTXT_BACKUP_DIR:-/var/backups/btxt}" -mindepth 1 -maxdepth 1 -type d -mtime +7 -exec rm -rf {} +
ls -lh "$out"

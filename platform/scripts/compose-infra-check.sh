#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

docker compose up -d mysql redis kafka
for attempt in $(seq 1 60); do
  healthy=$(docker compose ps --format '{{.Service}}={{.Health}}' | sort)
  if [[ $(grep -c '=healthy$' <<<"$healthy") -eq 3 ]]; then
    echo "infra healthy"
    exit 0
  fi
  sleep 2
done

docker compose ps
docker compose logs --tail=50 mysql redis kafka
echo "infra did not become healthy" >&2
exit 1

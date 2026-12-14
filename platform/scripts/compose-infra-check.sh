#!/usr/bin/env bash
set -euo pipefail

cd "$(dirname "$0")/.."

# V2-D10：默认只校验 mysql+redis（kafka 已降为 --profile mq，默认不启动）。
# 需要 kafka 时：BTXT_INFRA_SERVICES="mysql redis kafka" scripts/compose-infra-check.sh
services=${BTXT_INFRA_SERVICES:-"mysql redis"}
up_args=()
[[ "$services" == *"kafka"* ]] && up_args+=(--profile mq)

docker compose "${up_args[@]}" up -d $services
expected=$(echo "$services" | wc -w)
for attempt in $(seq 1 60); do
  healthy=$(docker compose "${up_args[@]}" ps --format '{{.Service}}={{.Health}}' $services | sort)
  if [[ $(grep -c '=healthy$' <<<"$healthy") -eq $expected ]]; then
    echo "infra healthy"
    exit 0
  fi
  sleep 2
done

docker compose "${up_args[@]}" ps
docker compose "${up_args[@]}" logs --tail=50 $services
echo "infra did not become healthy" >&2
exit 1

#!/usr/bin/env bash
# 实测：compose 网关 -> 真实 Python（开启 C0 内部验签）的 /api/** 转发是否带有效签名。
# 前置：docker compose --profile apps up -d 已完成，网关在 127.0.0.1:8080。
set -euo pipefail
BASE=http://127.0.0.1:8080
NAME=python-ai
GW=$(docker ps -qf name=quota-gateway | head -1)
[ -n "$GW" ] || { echo "网关容器未运行"; exit 1; }
GW_ENV=$(docker inspect "$GW" --format '{{range .Config.Env}}{{println .}}{{end}}')
SECRET=$(echo "$GW_ENV" | sed -n 's/^BOOKFRIEND_INTERNAL_AUTH_SECRET=//p')
[ -n "$SECRET" ] || { echo "gateway 未设置内部密钥"; exit 1; }
PY_BASE=$(echo "$GW_ENV" | sed -n 's/^PYTHON_AI_BASE_URL=//p')
[ "$PY_BASE" = "http://python-ai:8000" ] || { echo "网关上游不是 python-ai:8000（$PY_BASE）"; exit 1; }

if docker ps -a --format '{{.Names}}' | grep -qx "$NAME"; then
  echo "已存在名为 $NAME 的容器，拒绝覆盖"; exit 1
fi
cleanup() { docker rm -f "$NAME" >/dev/null 2>&1 || true; }
trap cleanup EXIT

docker run -d --name "$NAME" --network btxt-foundation_default -p 127.0.0.1:8099:8000 \
  -e BOOKFRIEND_INTERNAL_AUTH_SECRET="$SECRET" \
  -e PIP_INDEX_URL=http://mirrors.cloud.aliyuncs.com/pypi/simple/ \
  -e PIP_TRUSTED_HOST=mirrors.cloud.aliyuncs.com \
  -v /root/workspace/btxt-v2:/app -w /app python:3.12-slim \
  bash -lc 'pip install -q --no-cache-dir fastapi uvicorn python-multipart && PYTHONPATH=src exec python -m uvicorn bookfriend.server:app --host 0.0.0.0 --port 8000' \
  > /dev/null

health=""
for i in $(seq 1 60); do
  health=$(curl -s --max-time 4 -o /dev/null -w '%{http_code}' http://127.0.0.1:8099/api/health || true)
  [ "$health" = "200" ] && break
  [ $((i % 15)) -eq 0 ] && echo "waiting python-ai... ($((i * 2))s, last=$health)"
  sleep 2
done
echo "python_health=$health"
[ "$health" = "200" ] || { docker logs "$NAME" | tail -30; exit 1; }

unsigned=$(curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:8099/api/does-not-exist")
echo "direct_unsigned=$unsigned"

user="live$(date +%s)"
token=$(curl -fsS -X POST "$BASE/api/auth/register" -H 'Content-Type: application/json' \
  -d "{\"username\":\"$user\",\"password\":\"Password123\",\"displayName\":\"live\"}" \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["accessToken"])')

via_code=$(curl -s -o /tmp/live_via_body.json -w '%{http_code}' \
  -H "Authorization: Bearer $token" "$BASE/api/does-not-exist?probe=1")
echo "gateway_via_python=$via_code body=$(head -c 160 /tmp/live_via_body.json)"
encoded=$(curl -s -o /dev/null -w '%{http_code}' \
  -H "Authorization: Bearer $token" "$BASE/api/%64oes-not-exist?probe=1")
posted=$(curl -s -o /tmp/live_post_body.json -w '%{http_code}' -X POST \
  -H "Authorization: Bearer $token" -H 'Content-Type: application/json' \
  -d '{"probe":1}' "$BASE/api/does-not-exist")
deleted=$(curl -s -o /tmp/live_delete_body.json -w '%{http_code}' -X DELETE \
  -H "Authorization: Bearer $token" "$BASE/api/does-not-exist")
echo "encoded_path=$encoded post_body=$posted delete=$deleted"
health_via=$(curl -s -o /dev/null -w '%{http_code}' -H "Authorization: Bearer $token" "$BASE/api/health")
echo "gateway_health=$health_via"

test "$unsigned" = "401"
test "$via_code" = "404"
test "$encoded" = "404"
test "$health_via" = "200"
# 验签先于路由：POST/DELETE 到达 FastAPI 后返回 404/405 均属通过，401 或鉴权失败文案即失败
case "$posted" in 404|405) ;; *) echo "POST 验签未通过：$posted"; exit 1;; esac
case "$deleted" in 404|405) ;; *) echo "DELETE 验签未通过：$deleted"; exit 1;; esac
! grep -q '鉴权失败' /tmp/live_post_body.json
! grep -q '鉴权失败' /tmp/live_delete_body.json
grep -q '"request_id"' /tmp/live_via_body.json
grep -q '"request_id"' /tmp/live_post_body.json
echo "LIVE_C0_OK"

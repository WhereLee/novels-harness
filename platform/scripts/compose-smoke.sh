#!/usr/bin/env bash
# compose apps 冒烟：注册 → 上传（经网关 /commerce）→ 列表 → 未认证 401 / 上游不可用 502。
set -euo pipefail
base="${1:-http://127.0.0.1:8080}"
user="smoke$(date +%s)"
body="{\"username\":\"$user\",\"password\":\"Password123\",\"displayName\":\"smoke\"}"

token=$(curl -fsS -X POST "$base/api/auth/register" \
  -H 'Content-Type: application/json' -d "$body" \
  | python3 -c 'import sys,json; print(json.load(sys.stdin)["accessToken"])')

tmp=$(mktemp)
trap 'rm -f "$tmp"' EXIT
printf '第一章\n内容\n' > "$tmp"
book=$(curl -fsS -F "file=@$tmp;filename=smoke.txt" \
  -H "Authorization: Bearer $token" "$base/commerce/catalog/books")
echo "book=$book"

curl -fsS -H "Authorization: Bearer $token" "$base/commerce/catalog/books" \
  | python3 -c 'import sys,json; data=json.load(sys.stdin); assert data, "empty library"; print("books", len(data))'

anonymous=$(curl -s -o /dev/null -w '%{http_code}' "$base/api/harness/ping")
upstream=$(curl -s -o /dev/null -w '%{http_code}' \
  -H "Authorization: Bearer $token" "$base/api/harness/ping")
echo "anonymous=$anonymous upstream-unavailable=$upstream"
test "$anonymous" = "401"
test "$upstream" = "${EXPECT_UPSTREAM:-502}"
echo "compose smoke OK"

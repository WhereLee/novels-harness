#!/usr/bin/env python3
"""C2 迁移：把 Python 存量会话归属到部署管理员（cat_session_owners 回填）。

前置：会话所属书已存在于 commerce-core 且归属 BTXT_ADMIN_USER_ID；未导入的书会被跳过并提示。
用法：
  PYTHON_AI_BASE_URL=... BTXT_CORE_BASE_URL=... \
  BOOKFRIEND_INTERNAL_AUTH_SECRET=... BTXT_ADMIN_USER_ID=1 \
  python3 scripts/backfill_session_owners.py
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


PYTHON = env("PYTHON_AI_BASE_URL", "http://127.0.0.1:8000").rstrip("/")
CORE = env("BTXT_CORE_BASE_URL", "http://127.0.0.1:8081").rstrip("/")
SECRET = env("BOOKFRIEND_INTERNAL_AUTH_SECRET")
ADMIN = env("BTXT_ADMIN_USER_ID")


def fail(message: str) -> None:
    print(f"error: {message}", file=sys.stderr)
    raise SystemExit(2)


def get_json(url: str):
    parts = urllib.parse.urlsplit(url)
    target = parts.path + (f"?{parts.query}" if parts.query else "")
    request = urllib.request.Request(
        url, method="GET", headers=signed_headers("GET", target, b"")
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def signed_headers(method: str, target: str, body: bytes) -> dict[str, str]:
    timestamp = str(int(time.time()))
    nonce = secrets.token_hex(16)
    digest = hashlib.sha256(body).hexdigest()
    canonical = "\n".join([method.upper(), target, timestamp, nonce, digest])
    signature = hmac.new(SECRET.encode(), canonical.encode(), hashlib.sha256).hexdigest()
    return {
        "Content-Type": "application/json",
        "X-Bookfriend-Timestamp": timestamp,
        "X-Bookfriend-Nonce": nonce,
        "X-Bookfriend-Signature": signature,
    }


def register(session_id: str, book_id: int, user_id: int) -> str:
    target = "/internal/session-owners"
    body = json.dumps(
        {"session_id": session_id, "book_id": book_id, "user_id": user_id},
        separators=(",", ":"),
    ).encode()
    request = urllib.request.Request(
        CORE + target, data=body, method="POST", headers=signed_headers("POST", target, body)
    )
    try:
        with urllib.request.urlopen(request, timeout=10) as response:
            response.read()
        return "registered"
    except urllib.error.HTTPError as error:
        if error.code == 409:
            return "already-owned"
        return f"failed({error.code})"


def main() -> int:
    if not SECRET:
        fail("BOOKFRIEND_INTERNAL_AUTH_SECRET is required")
    if not ADMIN.isdigit():
        fail("BTXT_ADMIN_USER_ID must be the numeric admin user id")
    admin = int(ADMIN)
    books = get_json(PYTHON + "/api/books")
    stats = {"registered": 0, "already-owned": 0, "failed": 0, "skipped": 0}
    for book in books:
        book_id = str(book.get("id", ""))
        if not book_id.isdigit():
            print(f"skip book {book_id!r} (non-numeric id)")
            stats["skipped"] += 1
            continue
        try:
            sessions = get_json(f"{PYTHON}/api/harness/books/{book_id}/sessions")
        except urllib.error.HTTPError as error:
            print(f"skip book {book_id} sessions ({error.code})")
            stats["skipped"] += 1
            continue
        for session in sessions:
            session_id = str(session.get("id", ""))
            if not session_id:
                continue
            outcome = register(session_id, int(book_id), admin)
            stats[outcome if outcome in stats else "failed"] += 1
            print(f"session {session_id} book {book_id}: {outcome}")
    print("summary:", json.dumps(stats, sort_keys=True))
    return 0 if stats["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())

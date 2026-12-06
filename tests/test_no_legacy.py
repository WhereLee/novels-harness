from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "bookfriend"
RUNTIME = [
    "agent.py",
    "chat.py",
    "claims.py",
    "ingest.py",
    "library.py",
    "memory.py",
    "profile.py",
    "prompts.py",
    "server.py",
    "sessions.py",
    "state.py",
    "tools.py",
]
FORBIDDEN = [
    "射雕",
    "神雕",
    "黄药师",
    "郭靖",
    "周伯通",
    "黄蓉",
    "欧阳锋",
    "杨康",
    "金庸",
]


def test_runtime_has_no_legacy_book_terms() -> None:
    for name in RUNTIME:
        text = (ROOT / name).read_text(encoding="utf-8")
        for term in FORBIDDEN:
            assert term not in text, f"{name} still contains {term}"

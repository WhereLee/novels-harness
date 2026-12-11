#!/usr/bin/env python3
"""Export one harness session back to legacy JSONL for rollback (D-58)."""

from __future__ import annotations

import argparse
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))

from bookfriend.app.legacy import export_session  # noqa: E402
from bookfriend.harness.session.jsonl import JsonlSessionPersistence  # noqa: E402
from bookfriend.library import Library  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("session_id")
    parser.add_argument("--out", default="")
    parser.add_argument("--data-root", default=str(ROOT / "data"))
    args = parser.parse_args()

    data_root = Path(args.data_root)
    persistence = JsonlSessionPersistence(data_root / "harness" / "sessions")
    if not persistence.path(args.session_id).is_file():
        print(f"unknown session: {args.session_id}")
        return 2
    stat = persistence.stat(args.session_id)
    book_id = str(stat.header.metadata.get("bookId") or "")
    record = Library(data_root / "library").get(book_id) if book_id else None
    if record is None:
        print(f"unknown book for session: {book_id or args.session_id}")
        return 2
    out_root = (
        Path(args.out)
        if args.out
        else data_root
        / "backups"
        / f"rollback-export-{datetime.now(timezone.utc).strftime('%Y%m%d-%H%M%S')}"
    )
    out_dir = out_root / record.id / "sessions"
    result = export_session(persistence, args.session_id, record, out_dir)
    print(
        f"exported session={result['sessionId']} turns={result['turns']} "
        f"meta={result['metaPath']} log={result['logPath']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Small command-line surface for the Phase 1 harness session core."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .legacy import import_legacy_session
from .projections import default_registry
from .shadow import diff_legacy_messages
from .store import load_session


def _print_json(value: object) -> None:
    print(json.dumps(value, ensure_ascii=False, indent=2))


def cmd_inspect(args: argparse.Namespace) -> int:
    session = load_session(Path(args.path))
    _print_json(default_registry().session_view(session))
    return 0


def cmd_replay(args: argparse.Namespace) -> int:
    session = load_session(Path(args.path))
    for event in session.events:
        print(
            f"{event.seq:04d} {event.type:<20} "
            f"surface={event.surface_op or '-':<7} "
            f"{json.dumps(event.data, ensure_ascii=False)[:160]}"
        )
    print("\nmessages:")
    _print_json(session.derive_messages())
    return 0


def cmd_import(args: argparse.Namespace) -> int:
    session = import_legacy_session(
        Path(args.source),
        Path(args.destination),
        book_id=args.book_id,
        title=args.title,
    )
    print(
        json.dumps(
            {
                "session_id": session.header.id,
                "events": session.seq,
                "messages": len(session.derive_messages()),
            },
            ensure_ascii=False,
        )
    )
    return 0


def cmd_diff(args: argparse.Namespace) -> int:
    from bookfriend.session import SessionStore

    legacy = SessionStore(Path(args.legacy))
    shadow = load_session(Path(args.shadow))
    _print_json(diff_legacy_messages(legacy.messages(), shadow))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="bookfriend-harness")
    sub = parser.add_subparsers(dest="command", required=True)

    inspect = sub.add_parser("inspect", help="print projections for a session")
    inspect.add_argument("path")
    inspect.set_defaults(func=cmd_inspect)

    replay = sub.add_parser("replay", help="print events and derived messages")
    replay.add_argument("path")
    replay.set_defaults(func=cmd_replay)

    legacy = sub.add_parser("import-legacy", help="import an old turn-level JSONL")
    legacy.add_argument("source")
    legacy.add_argument("destination")
    legacy.add_argument("--book-id", default="")
    legacy.add_argument("--title", default="")
    legacy.set_defaults(func=cmd_import)

    diff = sub.add_parser("diff", help="diff legacy messages with a shadow session")
    diff.add_argument("legacy")
    diff.add_argument("shadow")
    diff.set_defaults(func=cmd_diff)
    return parser


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Regenerate the V1-06 machine-readable contract fixture."""

from __future__ import annotations

from bookfriend.harness.api import HarnessSessionService, write_contract_fixture
from bookfriend.harness.session import Session, SessionHeader

PATH = "docs/harness-v1/V1-06-contract.json"


def contract_session() -> Session:
    session = Session(SessionHeader(id="contract-session", created_at=0))
    session.append("turn/start", {"turn": 1}, time=0)
    session.append(
        "user/message",
        {"role": "user", "content": [{"type": "text", "text": "Hello contract"}]},
        time=0,
    )
    session.append(
        "assistant/message",
        {
            "turn": 1,
            "step": 1,
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "Hi"}],
                "source": {"kind": "model", "provider": "p", "model": "m"},
            },
            "stream": [],
        },
        time=0,
    )
    session.append(
        "ask/request",
        {"question": "Continue?", "options": ["yes", "no"]},
        time=0,
    )
    return session


def main() -> int:
    service = HarnessSessionService()
    service.register(contract_session())
    snapshot = service.snapshot("contract-session")
    write_contract_fixture(PATH, snapshot)
    print(f"wrote {PATH} seq={snapshot['seq']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

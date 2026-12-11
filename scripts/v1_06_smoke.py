#!/usr/bin/env python3
"""S9 wiring proof: mux + projection client over a live session surface."""

from __future__ import annotations

import json
from pathlib import Path

from bookfriend.harness.api import (
    HarnessSessionService,
    MuxConnection,
    ProjectionStream,
)
from bookfriend.harness.session import Session, SessionHeader


def main() -> int:
    session = Session(SessionHeader(id="v1-06-wiring", created_at=0))
    session.append("turn/start", {"turn": 1})
    session.append(
        "user/message",
        {"role": "user", "content": [{"type": "text", "text": "hello"}]},
    )
    service = HarnessSessionService()
    service.register(session)
    server = MuxConnection(service)
    client = ProjectionStream("st1")
    opened = server.handle(
        {"type": "open", "streamId": "st1", "sessionId": session.id}
    )[0]
    client.open(opened)
    client.accept(
        {
            "type": "accept",
            "streamId": "st1",
            "generation": opened["generation"],
            "seq": opened["seq"],
        }
    )
    server.handle(
        {
            "type": "accept",
            "streamId": "st1",
            "generation": opened["generation"],
            "seq": opened["seq"],
        }
    )
    session.append(
        "assistant/message",
        {
            "turn": 1,
            "step": 1,
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "hi"}],
                "source": {"kind": "model", "provider": "p", "model": "m"},
            },
            "stream": [],
        },
    )
    items = server.emit(session.id)
    applied = [client.item(frame) for frame in items]
    patches = [patch["key"] for frame in items for patch in frame["patches"]]

    # Two appends produce two contiguous items; drop the first one on the wire.
    session.append(
        "user/message",
        {"role": "user", "content": [{"type": "text", "text": "gap one"}]},
    )
    session.append(
        "user/message",
        {"role": "user", "content": [{"type": "text", "text": "gap two"}]},
    )
    ahead = server.emit(session.id)
    assert [frame["seq"] for frame in ahead] == [4, 5]
    dropped_seq = ahead[0]["seq"]
    gap_result = client.item(ahead[1])
    repair = server.read_page("st1", client.last_seq)[0]
    client.repair(repair)
    current = service.snapshot(session.id)["projections"]
    repair_matches_snapshot = all(
        client.applied[key] == entry["value"]
        for key, entry in current.items()
    )

    # Reconnect with a new connection generation and re-accept the baseline.
    reopened_server = MuxConnection(service)
    reopened = reopened_server.handle(
        {"type": "open", "streamId": "st1", "sessionId": session.id}
    )[0]
    old_seq = client.last_seq
    client.open(reopened)
    applied_while_pending = client.last_seq
    client.accept(
        {
            "type": "accept",
            "streamId": "st1",
            "generation": reopened["generation"],
            "seq": reopened["seq"],
        }
    )
    artifact = {
        "session": session.id,
        "seq": session.seq,
        "first_generation": opened["generation"],
        "reconnect_generation": reopened["generation"],
        "applied_results": applied,
        "patch_keys": sorted(set(patches)),
        "gap_result": gap_result,
        "dropped_seq": dropped_seq,
        "repair_seq": repair["seq"],
        "repair_matches_snapshot": repair_matches_snapshot,
        "pending_kept_old_seq": applied_while_pending == old_seq,
        "generation_advanced": reopened["generation"] > opened["generation"],
        "final_seq": client.last_seq,
        "verdict": "pass",
    }
    artifact["verdict"] = (
        "pass"
        if applied
        and "transcript" in patches
        and str(gap_result).startswith("repair:")
        and artifact["generation_advanced"]
        and repair_matches_snapshot
        and client.last_seq == session.seq
        else "fail"
    )
    Path("docs/harness-v1/V1-06-wiring.json").write_text(
        json.dumps(artifact, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(artifact, ensure_ascii=False, indent=2))
    return 0 if artifact["verdict"] == "pass" else 1


if __name__ == "__main__":
    raise SystemExit(main())

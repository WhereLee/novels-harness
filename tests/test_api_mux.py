from __future__ import annotations

from bookfriend.harness.api import HarnessSessionService, MuxConnection

from v1_06_helpers import live_session


def _open(connection: MuxConnection, stream_id: str = "st1") -> dict:
    return connection.handle(
        {"type": "open", "streamId": stream_id, "sessionId": "s1"}
    )[0]


def _accept(connection: MuxConnection, stream_id: str = "st1") -> None:
    connection.handle(
        {
            "type": "accept",
            "streamId": stream_id,
            "generation": connection.generation,
            "seq": 0,
        }
    )


def test_denied_open_has_no_side_effect() -> None:
    session = live_session()
    service = HarnessSessionService(authorizer=lambda _p, _r, _a: False)
    service.register(session)
    connection = MuxConnection(service)
    frame = _open(connection)
    assert frame["type"] == "error"
    assert frame["error"]["code"] == "ACCESS_DENIED"
    assert connection.streams == ()


def test_open_emit_and_cancel() -> None:
    session = live_session()
    service = HarnessSessionService()
    service.register(session)
    connection = MuxConnection(service)
    opened = _open(connection)
    assert opened["type"] == "open"
    assert opened["generation"] == connection.generation
    assert opened["snapshot"]["sessionId"] == "s1"
    assert connection.emit("s1") == []  # not accepted yet
    _accept(connection)
    session.append(
        "assistant/message",
        {
            "turn": 1,
            "step": 1,
            "message": {
                "role": "assistant",
                "content": [{"type": "text", "text": "ok"}],
                "source": {"kind": "model", "provider": "p", "model": "m"},
            },
            "stream": [],
        },
    )
    items = connection.emit("s1")
    assert len(items) == 1
    assert items[0]["type"] == "item"
    assert {p["key"] for p in items[0]["patches"]} >= {"transcript"}
    cancelled = connection.handle({"type": "cancel", "streamId": "st1"})[0]
    assert cancelled["type"] == "end"
    assert cancelled["reason"] == "cancelled"


def test_read_page_and_stale_cursor() -> None:
    service = HarnessSessionService()
    service.register(live_session())
    connection = MuxConnection(service)
    _open(connection)
    page = connection.read_page("st1", 0)[0]
    assert page["type"] == "item"
    assert page["seq"] == 2
    stale = connection.read_page("st1", 99)[0]
    assert stale["type"] == "error"
    assert stale["error"]["code"] == "STALE_CURSOR"


def test_unknown_session_and_duplicate_stream() -> None:
    service = HarnessSessionService()
    connection = MuxConnection(service)
    unknown = connection.handle(
        {"type": "open", "streamId": "st1", "sessionId": "missing"}
    )[0]
    assert unknown["error"]["code"] == "NOT_FOUND"
    service.register(live_session())
    _open(connection)
    duplicate = _open(connection)
    assert duplicate["error"]["code"] == "PROTOCOL_ERROR"


def test_close_ends_streams() -> None:
    service = HarnessSessionService()
    service.register(live_session())
    connection = MuxConnection(service)
    _open(connection)
    frames = connection.close()
    assert frames[0]["type"] == "end"
    assert frames[0]["reason"] == "carrier-lost"
    assert connection.streams == ()

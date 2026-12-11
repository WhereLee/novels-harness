from __future__ import annotations

from fastapi.testclient import TestClient

from bookfriend.harness.api import HarnessSessionService
from bookfriend.harness.api.fastapi import create_app
from bookfriend.harness.session import Session

from v1_06_helpers import live_session


def _app_with(session: Session):
    service = HarnessSessionService()
    service.register(session)
    return service, TestClient(create_app(service))


def test_unary_snapshot_and_missing_session() -> None:
    _service, client = _app_with(live_session())
    response = client.get("/api/harness/sessions/s1")
    assert response.status_code == 200
    payload = response.json()
    assert payload["seq"] == 2
    assert "transcript" in payload["projections"]
    assert client.get("/api/harness/sessions/missing").status_code == 404


def test_unary_page_stale_cursor_is_conflict() -> None:
    _service, client = _app_with(live_session())
    assert client.get(
        "/api/harness/sessions/s1/pages", params={"afterSeq": 0}
    ).status_code == 200
    assert client.get(
        "/api/harness/sessions/s1/pages", params={"afterSeq": 99}
    ).status_code == 409


def test_websocket_open_accept_emit_cancel() -> None:
    session = live_session()
    _service, client = _app_with(session)
    with client.websocket_connect("/api/remote.mux") as websocket:
        websocket.send_json(
            {"type": "open", "streamId": "st1", "sessionId": "s1"}
        )
        opened = websocket.receive_json()
        assert opened["type"] == "open"
        generation = opened["generation"]
        websocket.send_json(
            {
                "type": "accept",
                "streamId": "st1",
                "generation": generation,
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
                    "content": [{"type": "text", "text": "ok"}],
                    "source": {"kind": "model", "provider": "p", "model": "m"},
                },
                "stream": [],
            },
        )
        websocket.send_json(
            {
                "type": "accept",
                "streamId": "st1",
                "generation": generation,
                "seq": opened["seq"],
            }
        )
        item = websocket.receive_json()
        assert item["type"] == "item"
        assert {patch["key"] for patch in item["patches"]} >= {"transcript"}
        websocket.send_json({"type": "cancel", "streamId": "st1"})
        ended = websocket.receive_json()
        assert ended["type"] == "end"
        assert ended["reason"] == "cancelled"


def test_websocket_protocol_error_frame() -> None:
    _service, client = _app_with(live_session())
    with client.websocket_connect("/api/remote.mux") as websocket:
        websocket.send_json({"type": "bogus"})
        error = websocket.receive_json()
        assert error["type"] == "error"
        assert error["error"]["code"] == "PROTOCOL_ERROR"

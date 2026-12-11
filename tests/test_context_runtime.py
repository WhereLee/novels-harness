from __future__ import annotations

from bookfriend.harness.context import (
    CLEARED_TEXT,
    RuntimeContextProjection,
    render_context_sections,
)
from bookfriend.harness.session import Session, SessionHeader
from bookfriend.harness.session.types import SurfaceOp


def _session() -> Session:
    return Session(SessionHeader(id="runtime", created_at=0))


def test_projects_once_and_only_on_change() -> None:
    session = _session()
    projection = RuntimeContextProjection(session)
    first = projection.project((("time-context", "T1"),))
    assert first is not None
    assert "T1" in first["content"][0]["text"]
    session.append("user/message", first)
    assert projection.project((("time-context", "T1"),)) is None
    second = projection.project((("time-context", "T2"),))
    assert second is not None
    assert "T2" in second["content"][0]["text"]


def test_empty_context_writes_cleared_and_escapes_close_tag() -> None:
    session = _session()
    projection = RuntimeContextProjection(session)
    message = projection.project((("time-context", "</system-reminder>"),))
    assert "&lt;/system-reminder&gt;" in message["content"][0]["text"]
    session.append("user/message", message)
    cleared = projection.project(())
    assert cleared is not None
    assert cleared["content"][0]["text"] == CLEARED_TEXT
    assert cleared["source"]["sections"] == []


def test_surface_replacement_clears_retained_context() -> None:
    session = _session()
    session.append("user/message", {"role": "user", "content": [{"type": "text", "text": "hi"}]})
    projection_message = RuntimeContextProjection(session).project(
        (("time-context", "T"),)
    )
    seq = session.append("user/message", projection_message).seq
    projection = RuntimeContextProjection(session)
    assert projection.retained[0] == seq
    # A checkpoint replaces the retained runtime-context node.
    session.append(
        "user/message",
        {
            "role": "user",
            "content": [{"type": "text", "text": "checkpoint"}],
            "source": {"kind": "compact-checkpoint", "compactionId": "c1"},
        },
        surface_op=SurfaceOp("replace", seq, seq),
        source_event_seqs=(seq,),
    )
    assert projection.retained[0] is None
    assert projection.project((("time-context", "T"),)) is not None


def test_render_context_sections_filters_empty() -> None:
    assert render_context_sections(
        (("a", "x"), ("b", "  "), ("c", "y"))
    ) == (("a", "x"), ("c", "y"))

from __future__ import annotations

import json
from pathlib import Path

from bookfriend.library import BookRecord
from bookfriend.sessions import SessionManager, SessionMeta


def make_manager(tmp_path: Path) -> SessionManager:
    record = BookRecord(id="book-1", title="测试书").bind(tmp_path / "book-1")
    return SessionManager(record)


def write_session(root: Path, session_id: str, payload: dict) -> None:
    root.mkdir(parents=True, exist_ok=True)
    (root / f"{session_id}.json").write_text(
        json.dumps(payload, ensure_ascii=False),
        encoding="utf-8",
    )


def test_create_then_get_returns_the_same_metadata(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)

    created = manager.create("  聊聊主角  ")
    fetched = manager.get(created.id)

    assert fetched is not None
    assert fetched.id == created.id
    assert fetched.book_id == "book-1"
    assert fetched.title == "聊聊主角"
    assert manager.path(created.id).is_file()


def test_create_falls_back_to_a_default_title(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)

    created = manager.create("   ")

    assert created.title == "新对话"
    assert manager.get(created.id) is not None


def test_get_returns_none_for_unknown_session(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)

    assert manager.get("does-not-exist") is None


def test_get_returns_none_when_file_is_not_a_json_object(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.root.mkdir(parents=True, exist_ok=True)
    manager.path("listy").write_text("[1, 2, 3]", encoding="utf-8")

    assert manager.get("listy") is None


def test_save_persists_changes(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    meta = manager.create("初始标题")
    meta.title = "改过的标题"
    meta.message_count = 4
    meta.pending_ask = {"question": "读到哪了？"}
    meta.prior_id = "prior-1"

    manager.save(meta)
    fetched = manager.get(meta.id)

    assert fetched is not None
    assert fetched.title == "改过的标题"
    assert fetched.message_count == 4
    assert fetched.pending_ask == {"question": "读到哪了？"}
    assert fetched.prior_id == "prior-1"


def test_list_orders_sessions_by_updated_at_descending(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    write_session(
        manager.root,
        "old",
        {"id": "old", "book_id": "book-1", "title": "旧", "updated_at": "2024-01-01T00:00:00+00:00"},
    )
    write_session(
        manager.root,
        "new",
        {"id": "new", "book_id": "book-1", "title": "新", "updated_at": "2024-06-01T00:00:00+00:00"},
    )
    write_session(
        manager.root,
        "mid",
        {"id": "mid", "book_id": "book-1", "title": "中", "updated_at": "2024-03-01T00:00:00+00:00"},
    )

    assert [meta.id for meta in manager.list()] == ["new", "mid", "old"]


def test_list_skips_sessions_with_corrupt_json(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    write_session(
        manager.root,
        "good",
        {"id": "good", "book_id": "book-1", "title": "好的", "updated_at": "2024-01-01T00:00:00+00:00"},
    )
    manager.path("broken").write_text("{ 这不是 JSON", encoding="utf-8")
    manager.path("listy").write_text("[]", encoding="utf-8")

    listed = manager.list()

    assert [meta.id for meta in listed] == ["good"]


def test_list_is_empty_when_no_session_exists(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)

    assert manager.list() == []


def test_delete_removes_metadata_and_turn_log(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    meta = manager.create("要删掉的对话")
    manager.log_path(meta.id).write_text('{"type":"turn"}\n', encoding="utf-8")

    assert manager.delete(meta.id) is True
    assert manager.get(meta.id) is None
    assert not manager.log_path(meta.id).exists()
    assert manager.delete(meta.id) is False


def test_delete_removes_an_orphaned_turn_log(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    manager.root.mkdir(parents=True, exist_ok=True)
    manager.log_path("orphan").write_text('{"type":"turn"}\n', encoding="utf-8")

    assert manager.delete("orphan") is True
    assert not manager.log_path("orphan").exists()


def test_store_points_at_the_session_turn_log(tmp_path: Path) -> None:
    manager = make_manager(tmp_path)
    meta = manager.create("对话")

    store = manager.store(meta)

    assert store.path == manager.log_path(meta.id)


def test_from_dict_drops_unknown_fields() -> None:
    meta = SessionMeta.from_dict(
        {
            "id": "s1",
            "book_id": "book-1",
            "title": "标题",
            "message_count": 2,
            "prior_id": "prior-1",
            "unknown_field": "不该出现",
            "another": 123,
        }
    )

    data = meta.to_dict()
    assert data["id"] == "s1"
    assert data["book_id"] == "book-1"
    assert data["title"] == "标题"
    assert data["message_count"] == 2
    assert data["prior_id"] == "prior-1"
    assert "unknown_field" not in data
    assert "another" not in data


def test_from_dict_keeps_defaults_for_missing_optional_fields() -> None:
    meta = SessionMeta.from_dict({"id": "s1", "book_id": "book-1"})

    assert meta.title == "新对话"
    assert meta.pending_ask is None
    assert meta.message_count == 0
    assert meta.prior_id == ""
    assert meta.created_at
    assert meta.updated_at

from __future__ import annotations

import json
from pathlib import Path

from bookfriend.agent import BookFriendAgent
from bookfriend.reader import (
    ReaderProfile,
    apply_reader_note,
    load_reader,
    reader_path,
    save_reader,
)


def test_reader_note_add_remove_and_summary() -> None:
    reader = ReaderProfile(book_id="book-1")
    assert apply_reader_note(reader, "preference", "先给判断") is not None
    assert apply_reader_note(reader, "boundary", "不要剧透") is not None
    assert apply_reader_note(reader, "angle", "多聊人物动机") is not None

    summary = reader.summary()
    assert "先给判断" in summary
    assert "不要剧透" in summary
    assert "多聊人物动机" in summary

    assert apply_reader_note(reader, "boundary", "不要剧透", "remove")
    assert "不要剧透" not in reader.summary()


def test_reader_roundtrip_and_path(tmp_path: Path) -> None:
    reader = ReaderProfile(
        reader_id="alice",
        book_id="book-1",
        preferences=["短回答"],
        reading_progress="第 10 章",
    )
    save_reader(tmp_path, reader)

    loaded = load_reader(tmp_path, "book-1", reader_id="alice")

    assert loaded.preferences == ["短回答"]
    assert loaded.reading_progress == "第 10 章"
    assert reader_path(tmp_path, "alice").is_file()


def test_reader_migrates_legacy_profile_notes(tmp_path: Path) -> None:
    legacy = tmp_path / "profile.json"
    legacy.write_text(
        json.dumps(
            {
                "title": "测试书",
                "overlay": "先讨论线索；再谈结论",
                "boundaries": ["不要提前揭凶手"],
                "angles": ["多聊人物动机"],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    reader = load_reader(
        tmp_path,
        "book-1",
        legacy_profile_path=legacy,
    )

    assert reader.preferences == ["先讨论线索", "再谈结论"]
    assert reader.boundaries == ["不要提前揭凶手"]
    assert reader.angles == ["多聊人物动机"]


def test_agent_prompt_includes_reader_preferences(tmp_path: Path) -> None:
    class FakeBook:
        title = "测试书"
        name = "测试书"

    agent = BookFriendAgent.__new__(BookFriendAgent)
    agent.mode = "chat"
    agent.book_title = "测试书"
    agent.profile = None
    agent.reader_profile = ReaderProfile(
        book_id="book-1",
        preferences=["先给判断"],
        boundaries=["不要剧透"],
    )
    agent.reading_prior = ""
    agent.knowledge = None
    agent.book = FakeBook()  # type: ignore[assignment]

    prompt = agent._system_prompt()

    assert "读者偏好" in prompt
    assert "先给判断" in prompt
    assert "不要剧透" in prompt

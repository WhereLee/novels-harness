from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from bookfriend.agent import BookFriendAgent
from bookfriend.ingest import ingest_bytes, split_chapters
from bookfriend.library import Library
from bookfriend.memory import BookMemory
from bookfriend.profile import BookProfile
from bookfriend.prompts import build_system_prompt
from bookfriend.knowledge import KnowledgeStore, WikiEntry
from bookfriend.tools import BookTools
from bookfriend.usage import Usage
from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from bookfriend.harness.llm.compat import LLMResponse


def test_prompt_uses_book_title_without_legacy_names() -> None:
    prompt = build_system_prompt(
        "测试小说",
        "题材：悬疑\n边界：不要提前揭凶手",
    )

    assert "测试小说" in prompt
    assert "不要提前揭凶手" in prompt
    assert "射雕" not in prompt
    assert "黄药师" not in prompt


def test_system_prompt_keeps_rules_before_reading_preferences() -> None:
    prompt = build_system_prompt(
        "测试小说",
        "偏好：先给判断，再展开。",
    )

    assert prompt.index("写法：") < prompt.index("你的阅读偏好")
    assert "我接受一半" in prompt
    assert "reasoning 也用中文" in prompt


def test_prompt_requires_context_for_pronoun_attribution() -> None:
    prompt = build_system_prompt("测试小说")

    assert "他 / 她 / 它 / 此人 / 该人 / 那人 / 某 X" in prompt
    assert "read_chapter 读命中位置前后文" in prompt


def test_split_chapters_detects_chinese_headings() -> None:
    chapters = split_chapters(
        "第一章 开端\n张三走进房间。\n"
        "第二章 转折\n李四离开。\n"
        "第三章 结局\n王五出现。\n"
    )

    assert [chapter.title for chapter in chapters] == [
        "第一章 开端",
        "第二章 转折",
        "第三章 结局",
    ]
    assert "张三" in "\n".join(chapters[0].lines)


def test_ingest_creates_library_book_and_manifest(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data=(
            "第一章 开端\n张三走进房间。\n"
            "第二章 转折\n李四离开。\n"
        ).encode("utf-8"),
        title="测试小说",
        author="某人",
        source_file="test.txt",
    )

    assert record.chapter_count == 2
    assert record.char_count > 0
    book = Book(library.root, record.id, title=record.title)
    assert book.describe()["book"] == "测试小说"
    assert "张三" in book.read(1, 1, 10)["text"]


def test_ingest_detects_gb18030(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data="第一章 开端\n张三走进房间。\n".encode("gb18030"),
        title="编码测试",
    )

    assert record.encoding == "gb18030"
    book = Book(library.root, record.id, title=record.title)
    assert "张三" in book.read(1, 1, 10)["text"]


def test_no_headings_falls_back_to_chunks(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data=("这一行没有章节标题。\n" * 1200).encode("utf-8"),
        title="无章节",
    )

    assert record.chapter_count >= 2
    book = Book(library.root, record.id, title=record.title)
    assert "片段" in book.describe()["chapters"][0]["title"]


def test_empty_text_is_rejected(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    with pytest.raises(ValueError):
        ingest_bytes(
            library,
            data=b"   \n\n",
            title="空书",
        )


def test_book_memory_unavailable_is_friendly(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data="第一章 开端\n张三走进房间。\n".encode("utf-8"),
        title="无卡片",
    )
    book = Book(library.root, record.id, title=record.title)
    tools = BookTools(book, None, Usage(), memory=None)  # type: ignore[arg-type]

    result = tools.execute("book_memory", {"kind": "scenes"})

    assert result["available"] is False
    assert "search_text" in result["note"]


def test_wiki_tools_search_and_get_active_entries(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data="第一章 开端\n张三走进房间。\n".encode("utf-8"),
        title="知识库",
    )
    book = Book(library.root, record.id, title=record.title)
    knowledge = KnowledgeStore(record.knowledge_root)
    knowledge.wiki.create(
        WikiEntry(
            id="wiki-1",
            book_id=record.id,
            page="张三",
            claim="走进房间",
            sources=[
                {
                    "chapter": 1,
                    "start": 1,
                    "end": 1,
                    "quote": "张三走进房间。",
                }
            ],
        )
    )
    knowledge.wiki.promote("wiki-1")
    tools = BookTools(
        book,
        None,  # type: ignore[arg-type]
        Usage(),
        knowledge=knowledge,
    )

    search = tools.execute("wiki_search", {"query": "张三"})
    fetched = tools.execute("wiki_get", {"id": "wiki-1"})

    assert search["available"] is True
    assert search["results"][0]["page"] == "张三"
    assert fetched["available"] is True
    assert fetched["entry"]["claim"] == "走进房间"


class PromptClient:
    def __init__(self) -> None:
        self.messages: list[dict[str, Any]] = []

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        self.messages = messages
        return LLMResponse(
            content="好。",
            tool_calls=[],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=2,
            finish_reason="stop",
        )


def test_empty_character_cards_are_reported_as_unavailable(
    tmp_path: Path,
) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data="第一章 开端\n张三走进房间。\n".encode("utf-8"),
        title="无人物卡",
    )
    book = Book(library.root, record.id, title=record.title)
    tools = BookTools(
        book,
        None,  # type: ignore[arg-type]
        Usage(),
        memory=BookMemory(record.memory_root),
    )

    result = tools.execute("book_memory", {"kind": "characters"})

    assert result["available"] is False
    assert "search_text" in result["note"]


def test_profile_note_tool_calls_server_callback(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data="第一章 开端\n张三走进房间。\n".encode("utf-8"),
        title="测试小说",
    )
    book = Book(library.root, record.id, title=record.title)
    calls: list[tuple[str, str, str]] = []

    def update(kind: str, note: str, action: str) -> dict[str, Any]:
        calls.append((kind, note, action))
        return {"updated": True, "version": 2}

    tools = BookTools(
        book,
        None,  # type: ignore[arg-type]
        Usage(),
        profile_update=update,
    )
    result = tools.execute(
        "update_reading_profile",
        {"kind": "preference", "note": "  用户偏好短回答。  "},
    )

    assert result["updated"] is True
    assert calls == [("preference", "用户偏好短回答。", "add")]

    readonly = BookTools(book, None, Usage())  # type: ignore[arg-type]
    assert (
        readonly.execute(
            "update_reading_profile",
            {"kind": "preference", "note": "不要记这个。"},
        )["updated"]
        is False
    )


def test_research_mode_only_gets_read_only_tools(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data="第一章 开端\n张三走进房间。\n".encode("utf-8"),
        title="测试小说",
    )
    book = Book(library.root, record.id, title=record.title)
    provider = ProviderConfig(
        name="fake",
        api_key="",
        base_url="http://127.0.0.1",
        timeout=1,
        max_retries=1,
        max_output_tokens=1024,
    )
    model = ModelSpec(alias="fake", provider="fake", model="fake")
    agent = BookFriendAgent(
        book,
        provider,
        model,
        mode="research",
        max_steps=3,
        max_tool_calls=1,
        time_budget_s=10,
    )

    names = {
        schema["function"]["name"]
        for schema in agent.tool_schemas
    }
    assert "search_text" in names
    assert "read_chapter" in names
    assert "research" not in names
    assert "ask_user" not in names
    assert "web_search" not in names
    assert "update_reading_profile" not in names


def test_agent_prompt_is_built_from_uploaded_book(tmp_path: Path) -> None:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data="第一章 开端\n张三走进房间。\n".encode("utf-8"),
        title="测试小说",
    )
    book = Book(library.root, record.id, title=record.title)
    profile = BookProfile(
        title="测试小说",
        genre="悬疑",
        themes=["记忆"],
        overlay="不要提前揭凶手。",
    )
    provider = ProviderConfig(
        name="fake",
        api_key="",
        base_url="http://127.0.0.1",
        timeout=1,
        max_retries=1,
        max_output_tokens=1024,
    )
    model = ModelSpec(alias="fake", provider="fake", model="fake")
    agent = BookFriendAgent(
        book,
        provider,
        model,
        book_title=record.title,
        profile=profile,
        max_steps=3,
        max_tool_calls=1,
        time_budget_s=10,
    )
    client = PromptClient()
    agent.client = client  # type: ignore[assignment]

    agent.run_question("张三是谁？")

    system = client.messages[0]["content"]
    assert "测试小说" in system
    assert "悬疑" in system
    assert "不要提前揭凶手" in system
    assert "射雕" not in system
    assert "黄药师" not in system

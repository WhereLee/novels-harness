from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bookfriend.deep_read import DeepReader
from bookfriend.ingest import ingest_bytes
from bookfriend.library import Library
from bookfriend.profile import load_profile
from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import LLMResponse


def provider() -> ProviderConfig:
    return ProviderConfig(
        name="test",
        api_key="test",
        base_url="https://example.test",
        timeout=10,
        max_retries=1,
        max_output_tokens=4096,
    )


def model() -> ModelSpec:
    return ModelSpec("test", "test", "test")


def response(content: str) -> LLMResponse:
    return LLMResponse(
        content=content,
        tool_calls=[],
        annotations=[],
        prompt_tokens=10,
        completion_tokens=5,
        finish_reason="stop",
    )


class FakeClient:
    def __init__(
        self,
        *,
        fail_chapter: str | None = None,
        summary_repeat: int = 300,
    ):
        self.fail_chapter = fail_chapter
        self.summary_repeat = summary_repeat
        self.chapter_calls = 0
        self.merge_calls = 0
        self.brief_calls = 0
        self.profile_calls = 0

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        system = str(messages[0].get("content", ""))
        user = str(messages[-1].get("content", ""))
        if "章节概写员" in system:
            self.chapter_calls += 1
            if self.fail_chapter and self.fail_chapter in user:
                raise RuntimeError("chapter boom")
            return response(
                "这一章的情节概写。" * self.summary_repeat
            )
        if "整书阅读整理员" in system:
            self.merge_calls += 1
            return response("合并后的段落概写。")
        if "整书阅读助理" in system or "全书阅读助理" in system:
            self.brief_calls += 1
            return response("全书小抄：人物、事件、主题和边界。")
        if "阅读助理" in system:
            self.profile_calls += 1
            return response(
                json.dumps(
                    {
                        "genre": "武侠",
                        "narrative_style": "章回体",
                        "cast": [{"name": "张三", "role": "主角"}],
                        "terms": ["旧车票"],
                        "themes": ["承诺"],
                        "boundaries": [],
                        "angles": ["讨论张三"],
                        "overlay": "",
                        "confidence": "medium",
                    },
                    ensure_ascii=False,
                )
            )
        return response("ok")


def make_book(tmp_path: Path) -> tuple[Any, Book]:
    library = Library(tmp_path / "library")
    record = ingest_bytes(
        library,
        data=(
            "第一章 开端\n张三走进房间。\n"
            "第二章 转折\n李四离开。\n"
            "第三章 结局\n王五出现。\n"
        ).encode("utf-8"),
        title="测试小说",
        author="某人",
    )
    return record, Book(library.root, record.id, title=record.title)


def test_deep_read_summarizes_every_chapter_and_builds_brief(
    tmp_path: Path,
) -> None:
    record, book = make_book(tmp_path)
    fake = FakeClient()
    reader = DeepReader(
        record,
        book,
        provider=provider(),
        model=model(),
        client_factory=lambda: fake,
        concurrency=2,
    )

    result = reader.run()

    assert result["completed"] == 3
    assert result["failed"] == 0
    assert fake.chapter_calls == 3
    assert fake.brief_calls == 1
    assert fake.profile_calls == 1
    assert record.status == "ready"
    assert record.progress["phase"] == "ready"
    assert record.book_brief_path.is_file()
    assert "全书小抄" in record.book_brief_path.read_text(encoding="utf-8")
    profile = load_profile(record.profile_path)
    assert profile is not None
    assert profile.genre == "武侠"
    for seq in (1, 2, 3):
        data = json.loads(
            (record.summaries_dir / f"{seq:03d}.json").read_text(
                encoding="utf-8"
            )
        )
        assert data["status"] == "done"
        assert len(data["summary"]) > 1000


def test_deep_read_resumes_without_repeating_chapter_calls(
    tmp_path: Path,
) -> None:
    record, book = make_book(tmp_path)
    first = FakeClient()
    DeepReader(
        record,
        book,
        provider=provider(),
        model=model(),
        client_factory=lambda: first,
        concurrency=2,
    ).run()
    assert first.chapter_calls == 3

    second = FakeClient()
    DeepReader(
        record,
        book,
        provider=provider(),
        model=model(),
        client_factory=lambda: second,
        concurrency=2,
    ).run()

    assert second.chapter_calls == 0
    assert second.brief_calls == 1


def test_deep_read_reuses_finished_merge_blocks(
    tmp_path: Path,
    monkeypatch: Any,
) -> None:
    monkeypatch.setenv("BOOKFRIEND_MERGE_INPUT_CHARS", "20000")
    record, book = make_book(tmp_path)
    first = FakeClient(summary_repeat=900)
    DeepReader(
        record,
        book,
        provider=provider(),
        model=model(),
        client_factory=lambda: first,
        concurrency=2,
    ).run()
    assert first.merge_calls > 0

    second = FakeClient(summary_repeat=900)
    DeepReader(
        record,
        book,
        provider=provider(),
        model=model(),
        client_factory=lambda: second,
        concurrency=2,
    ).run()

    assert second.chapter_calls == 0
    assert second.merge_calls == 0
    assert second.brief_calls == 1


def test_deep_read_continues_when_one_chapter_fails(
    tmp_path: Path,
) -> None:
    record, book = make_book(tmp_path)
    fake = FakeClient(fail_chapter="第一章")
    DeepReader(
        record,
        book,
        provider=provider(),
        model=model(),
        client_factory=lambda: fake,
        concurrency=2,
    ).run()

    assert record.status == "ready"
    assert record.progress["failed"] == 1
    assert "1 章概写失败" in record.error
    failed = json.loads(
        (record.summaries_dir / "001.json").read_text(encoding="utf-8")
    )
    assert failed["status"] == "error"
    assert (record.summaries_dir / "002.json").is_file()

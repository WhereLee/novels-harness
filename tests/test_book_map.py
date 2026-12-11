from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bookfriend.book_map import BookMap, build_book_map, write_book_map
from bookfriend.usage import Usage
from novel_harness.book import Book
from bookfriend.harness.llm.compat import LLMResponse


def make_book(tmp_path: Path) -> Book:
    raw = tmp_path / "book-1" / "raw"
    raw.mkdir(parents=True)
    (raw / "001_第一章.txt").write_text(
        "第一章 开端\n张三走进房间。\n",
        encoding="utf-8",
    )
    (raw / "002_第二章.txt").write_text(
        "第二章 转折\n李四离开房间。\n",
        encoding="utf-8",
    )
    manifest = {
        "sections": [
            {
                "seq": 1,
                "kind": "chapter",
                "title": "第一章 开端",
                "file": "001_第一章.txt",
                "chars": 10,
            },
            {
                "seq": 2,
                "kind": "chapter",
                "title": "第二章 转折",
                "file": "002_第二章.txt",
                "chars": 10,
            },
        ]
    }
    (raw / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )
    return Book(tmp_path, "book-1", title="测试书")


def write_memory(book: Book, **payload: Any) -> None:
    memory = book.root / "memory"
    memory.mkdir(parents=True, exist_ok=True)
    for name, key in (
        ("chapter_map.json", "chapters"),
        ("characters.json", "characters"),
        ("scenes.json", "scenes"),
    ):
        (memory / name).write_text(
            json.dumps(payload.get(key, []), ensure_ascii=False),
            encoding="utf-8",
        )


def test_book_map_queries_structured_memory(tmp_path: Path) -> None:
    book = make_book(tmp_path)
    write_memory(
        book,
        chapters=[
            {"seq": 1, "title": "第一章", "summary": "张三出场"},
            {"seq": 2, "title": "第二章", "summary": "李四离开"},
        ],
        characters=[
            {
                "name": "张三",
                "aliases": ["小张"],
                "first_chapter": 1,
                "key_chapters": [1],
                "description": "走进房间的人",
            }
        ],
        scenes=[
            {
                "title": "房间",
                "chapters": [1, 2],
                "summary": "张三和李四在房间",
                "keywords": ["房间"],
            }
        ],
    )
    book_map = BookMap(book.root, book.root / "memory")

    chapters = book_map.query("chapters", "张三")
    characters = book_map.query("characters", "小张")
    scenes = book_map.query("scenes", "李四")

    assert chapters["results"][0]["seq"] == 1
    assert characters["results"][0]["name"] == "张三"
    assert scenes["results"][0]["title"] == "房间"


def test_book_map_sync_picks_up_memory_changes(tmp_path: Path) -> None:
    book = make_book(tmp_path)
    write_memory(book, chapters=[{"seq": 1, "title": "旧", "summary": "旧"}])
    book_map = BookMap(book.root)
    assert book_map.query("chapters")["results"][0]["title"] == "旧"

    write_memory(book, chapters=[{"seq": 1, "title": "新", "summary": "新"}])
    assert book_map.query("chapters")["results"][0]["title"] == "新"


class FakeClient:
    def __init__(self, content: str):
        self.content = content
        self.calls: list[list[dict[str, Any]]] = []

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        self.calls.append(messages)
        return LLMResponse(
            content=self.content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=10,
            finish_reason="stop",
        )


class SequenceClient:
    def __init__(self, contents: list[str]):
        self.contents = contents
        self.calls: list[list[dict[str, Any]]] = []

    def chat(self, messages: list[dict[str, Any]], **kwargs: Any) -> LLMResponse:
        self.calls.append(messages)
        content = (
            self.contents.pop(0)
            if self.contents
            else '{"chapters": [], "characters": [], "scenes": []}'
        )
        return LLMResponse(
            content=content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=10,
            finish_reason="stop",
        )


def test_build_book_map_completes_missing_chapter_summaries(
    tmp_path: Path,
) -> None:
    book = make_book(tmp_path)
    first = {
        "chapters": [
            {"seq": 1, "title": "第一章 开端", "summary": "张三出场"}
        ],
        "characters": [],
        "scenes": [],
    }
    second = {
        "chapters": [
            {"seq": 2, "title": "第二章 转折", "summary": "李四离开"}
        ]
    }
    client = SequenceClient(
        [
            json.dumps(first, ensure_ascii=False),
            json.dumps(second, ensure_ascii=False),
        ]
    )
    usage = Usage()

    result = build_book_map(
        client,
        book,
        title="测试书",
        usage=usage,
        complete_chapters=True,
    )

    by_seq = {item["seq"]: item for item in result["chapters"]}
    assert by_seq[2]["summary"] == "李四离开"
    assert result["summary_batches"] == 1
    assert usage.llm_calls == 2


def test_book_map_keeps_every_chapter_for_large_books(
    tmp_path: Path,
) -> None:
    root = tmp_path / "book-1"
    raw = root / "raw"
    raw.mkdir(parents=True)
    sections = []
    for seq in range(1, 251):
        name = f"{seq:03d}_第{seq}章.txt"
        (raw / name).write_text(f"第{seq}章\n内容 {seq}\n", encoding="utf-8")
        sections.append(
            {
                "seq": seq,
                "kind": "chapter",
                "title": f"第{seq}章",
                "file": name,
                "chars": 10,
            }
        )
    (raw / "manifest.json").write_text(
        json.dumps({"sections": sections}, ensure_ascii=False),
        encoding="utf-8",
    )
    book = Book(tmp_path, "book-1", title="大书")
    client = FakeClient(
        json.dumps(
            {"chapters": [], "characters": [], "scenes": []},
            ensure_ascii=False,
        )
    )

    result = build_book_map(client, book, title="大书")
    write_book_map(book.root, result)

    written = json.loads(
        (book.root / "memory" / "chapter_map.json").read_text(
            encoding="utf-8"
        )
    )
    assert len(result["chapters"]) == 250
    assert len(written) == 250


def test_build_book_map_prefers_chapter_title_over_numeric_seq(
    tmp_path: Path,
) -> None:
    book = make_book(tmp_path)
    payload = {
        "chapters": [
            {
                "seq": 1,
                "title": "第二章 转折",
                "summary": "李四离开房间",
            }
        ],
        "characters": [],
        "scenes": [],
    }
    client = FakeClient(json.dumps(payload, ensure_ascii=False))

    result = build_book_map(client, book, title="测试书")

    assert result["chapters"][1]["seq"] == 2
    assert result["chapters"][1]["summary"] == "李四离开房间"


def test_build_book_map_validates_chapters_and_writes_files(
    tmp_path: Path,
) -> None:
    book = make_book(tmp_path)
    payload = {
        "chapters": [{"seq": 1, "summary": "张三出场"}],
        "characters": [
            {
                "name": "张三",
                "aliases": ["小张"],
                "first_chapter": 1,
                "key_chapters": [1, 99],
                "description": "走进房间",
            }
        ],
        "scenes": [
            {
                "title": "房间",
                "chapters": [1, 99],
                "summary": "张三在房间",
                "keywords": ["房间"],
            }
        ],
    }
    client = FakeClient(json.dumps(payload, ensure_ascii=False))
    usage = Usage()

    result = build_book_map(
        client,
        book,
        title="测试书",
        usage=usage,
    )
    write_book_map(book.root, result)

    assert result["chapters"][0]["seq"] == 1
    assert result["characters"][0]["key_chapters"] == [1]
    assert result["scenes"][0]["chapters"] == [1]
    assert usage.llm_calls == 1
    assert (book.root / "memory" / "characters.json").is_file()

    book_map = BookMap(book.root)
    assert book_map.query("characters", "张三")["results"][0]["name"] == "张三"

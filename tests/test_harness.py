from __future__ import annotations

import json
from pathlib import Path

from novel_harness.book import Book
from novel_harness.harness import Harness


def make_book(tmp_path: Path) -> Book:
    raw = tmp_path / "测试书" / "raw"
    raw.mkdir(parents=True)
    (raw / "001_第一章.txt").write_text(
        "第一行\n这一招叫作亢龙有悔，掌法的精要不在亢字而在悔字。\n第三行\n",
        encoding="utf-8",
    )
    manifest = {
        "sections": [
            {
                "seq": 1,
                "kind": "chapter",
                "title": "第一章",
                "file": "001_第一章.txt",
                "chars": 30,
            }
        ]
    }
    (raw / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False), encoding="utf-8"
    )
    return Book(tmp_path, "测试书")


def test_quote_in_text_accepts_exact_and_ellipsis(tmp_path: Path) -> None:
    text = "第一行\n这一招叫作亢龙有悔，掌法的精要不在亢字而在悔字。\n第三行\n"
    assert Harness._quote_in_text("亢龙有悔，掌法的精要不在亢字而在悔字", text)
    assert Harness._quote_in_text("第一行……第三行", text)


def test_quote_in_text_rejects_fabrication(tmp_path: Path) -> None:
    text = "第一行\n这一招叫作亢龙有悔，掌法的精要不在亢字而在悔字。\n第三行\n"
    assert not Harness._quote_in_text("这一招叫作飞龙在天", text)


def test_compact_tool_messages_keeps_recent_full() -> None:
    messages = []
    for index in range(8):
        messages.append(
            {
                "role": "tool",
                "name": "read_chapter",
                "content": json.dumps(
                    {
                        "chapter": index,
                        "start": 1,
                        "end": 10,
                        "text": "x" * 2000,
                    },
                    ensure_ascii=False,
                ),
            }
        )
    compacted = Harness._compact_tool_messages(messages, keep_last=3)
    assert compacted == 5
    first = json.loads(messages[0]["content"])
    assert first["compacted"] is True
    assert len(first["text"]) < 500
    last = json.loads(messages[-1]["content"])
    assert "compacted" not in last


def test_finish_validation_checks_chapter_and_quote(tmp_path: Path) -> None:
    harness = Harness.__new__(Harness)
    harness.book = make_book(tmp_path)
    errors, citations = harness._validate_finish(
        {
            "answer": "这是主观判断，我选亢龙有悔。",
            "evidence_level": "主观",
            "citations": [
                {
                    "chapter": 1,
                    "lines": "2",
                    "quote": "这一招叫作亢龙有悔，掌法的精要不在亢字而在悔字。",
                }
            ],
        }
    )
    assert errors == []
    assert citations[0]["quote_verified"] is True

    errors, _ = harness._validate_finish(
        {
            "answer": "编造的引用。",
            "evidence_level": "原著明说",
            "citations": [{"chapter": 1, "lines": "2", "quote": "根本不存在的一句话"}],
        }
    )
    assert any("未在第 1 章原文中找到" in error for error in errors)

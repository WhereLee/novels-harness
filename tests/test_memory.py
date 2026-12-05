from __future__ import annotations

from pathlib import Path

from bookfriend.memory import BookMemory


ROOT = Path(__file__).resolve().parents[1] / "data" / "book_memory"


def test_memory_has_cards() -> None:
    memory = BookMemory(ROOT)
    assert len(memory.chapters) == 40
    assert len(memory.characters) >= 20
    assert len(memory.scenes) >= 20


def test_memory_queries() -> None:
    memory = BookMemory(ROOT)
    chapters = memory.query("chapters", "张家口", 3)
    assert chapters["results"]
    characters = memory.query("characters", "蓉儿", 3)
    assert characters["results"][0]["name"] == "黄蓉"
    scenes = memory.query("scenes", "约定", 3)
    assert scenes["results"]


def test_memory_matches_natural_language_scene_query() -> None:
    memory = BookMemory(ROOT)
    scenes = memory.query("scenes", "郭靖跟成吉思汗论英雄", 3)
    assert scenes["results"]
    assert scenes["results"][0]["title"] == "华山论剑"
    assert 40 in scenes["results"][0]["chapters"]

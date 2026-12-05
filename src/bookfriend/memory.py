from __future__ import annotations

import json
from pathlib import Path
from typing import Any


class BookMemory:
    """Navigation cards for the book. Not evidence; the raw text is evidence."""

    def __init__(self, root: Path):
        self.root = root
        self.chapters = self._load("chapter_map.json")
        self.characters = self._load("characters.json")
        self.scenes = self._load("scenes.json")

    def _load(self, name: str) -> list[dict[str, Any]]:
        path = self.root / name
        if not path.is_file():
            return []
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []

    def query(self, kind: str, query: str = "", limit: int = 12) -> dict[str, Any]:
        kind = kind.strip().lower()
        query = query.strip()
        limit = max(1, min(int(limit), 40))
        if kind == "chapters":
            return {
                "kind": kind,
                "query": query,
                "results": self._filter_chapters(query, limit),
                "note": "章节卡只作导航；具体情节回原文。",
            }
        if kind in ("characters", "character"):
            return {
                "kind": "characters",
                "query": query,
                "results": self._filter_characters(query, limit),
                "note": "人物卡只作导航；具体情节回原文。",
            }
        if kind in ("scenes", "scene"):
            return {
                "kind": "scenes",
                "query": query,
                "results": self._filter_scenes(query, limit),
                "note": "场景卡只作导航；具体情节回原文。",
            }
        return {
            "kind": "all",
            "counts": {
                "chapters": len(self.chapters),
                "characters": len(self.characters),
                "scenes": len(self.scenes),
            },
            "characters": [
                {"name": item.get("name"), "aliases": item.get("aliases", [])}
                for item in self.characters[:20]
            ],
            "note": "先选 kind：chapters / characters / scenes。",
        }

    def _filter_chapters(self, query: str, limit: int) -> list[dict[str, Any]]:
        rows = self.chapters
        if query:
            rows = [
                item
                for item in rows
                if query in str(item.get("title", ""))
                or query in str(item.get("summary", ""))
            ]
        return [
            {
                "seq": item.get("seq"),
                "title": item.get("title"),
                "summary": item.get("summary"),
            }
            for item in rows[:limit]
        ]

    def _filter_characters(self, query: str, limit: int) -> list[dict[str, Any]]:
        rows = self.characters
        if query:
            rows = [
                item
                for item in rows
                if query in str(item.get("name", ""))
                or any(query in str(alias) for alias in item.get("aliases", []))
            ]
        return [
            {
                "name": item.get("name"),
                "aliases": item.get("aliases", []),
                "first_chapter": item.get("first_chapter"),
                "key_chapters": item.get("key_chapters", []),
                "description": item.get("description"),
            }
            for item in rows[:limit]
        ]

    def _filter_scenes(self, query: str, limit: int) -> list[dict[str, Any]]:
        rows = self.scenes
        if query:
            rows = [
                item
                for item in rows
                if query in str(item.get("title", ""))
                or query in str(item.get("summary", ""))
                or any(query in str(keyword) for keyword in item.get("keywords", []))
            ]
        return [
            {
                "title": item.get("title"),
                "chapters": item.get("chapters", []),
                "summary": item.get("summary"),
            }
            for item in rows[:limit]
        ]

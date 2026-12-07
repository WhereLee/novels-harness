from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from novel_harness.book import Book

_SLUG_RE = re.compile(r"[^0-9A-Za-z\u4e00-\u9fff]+")


def slugify(text: str, *, fallback: str = "book") -> str:
    slug = _SLUG_RE.sub("-", text.strip()).strip("-").lower()
    return slug[:48] or fallback


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class BookRecord:
    id: str
    title: str
    author: str = ""
    status: str = "ready"
    error: str = ""
    source_file: str = ""
    encoding: str = "utf-8"
    chapter_count: int = 0
    char_count: int = 0
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    profile_version: int = 0
    progress: dict[str, Any] = field(default_factory=dict)

    @property
    def root(self) -> Path:
        return self._root

    def bind(self, root: Path) -> "BookRecord":
        self._root = root
        return self

    @property
    def raw_root(self) -> Path:
        return self.root / "raw"

    @property
    def memory_root(self) -> Path:
        return self.root / "memory"

    @property
    def profile_path(self) -> Path:
        return self.root / "profile.json"

    @property
    def sessions_dir(self) -> Path:
        return self.root / "sessions"

    @property
    def summaries_dir(self) -> Path:
        return self.root / "summaries"

    @property
    def book_brief_path(self) -> Path:
        return self.root / "book_brief.md"

    @property
    def book_json_path(self) -> Path:
        return self.root / "book.json"

    def book(self, library_root: Path) -> Book:
        return Book(library_root, self.id, title=self.title)

    def save(self) -> None:
        self.updated_at = _now()
        self.root.mkdir(parents=True, exist_ok=True)
        self.book_json_path.write_text(
            json.dumps(self.to_dict(), ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def to_dict(self) -> dict[str, Any]:
        data = asdict(self)
        data.pop("_root", None)
        return data

    @classmethod
    def from_dict(
        cls,
        data: dict[str, Any],
        root: Path,
    ) -> "BookRecord":
        allowed = {
            "id",
            "title",
            "author",
            "status",
            "error",
            "source_file",
            "encoding",
            "chapter_count",
            "char_count",
            "created_at",
            "updated_at",
            "profile_version",
            "progress",
        }
        record = cls(
            **{key: value for key, value in data.items() if key in allowed}
        )
        return record.bind(root)


class Library:
    def __init__(self, root: Path):
        self.root = root
        self.root.mkdir(parents=True, exist_ok=True)

    def new_id(self, title: str) -> str:
        stamp = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S")
        slug = slugify(title)
        book_id = f"{slug}-{stamp}"
        suffix = 2
        while (self.root / book_id).exists():
            book_id = f"{slug}-{stamp}-{suffix}"
            suffix += 1
        return book_id

    def create_record(
        self,
        *,
        title: str,
        author: str = "",
        source_file: str = "",
        encoding: str = "utf-8",
    ) -> BookRecord:
        book_id = self.new_id(title)
        root = self.root / book_id
        root.mkdir(parents=True, exist_ok=False)
        record = BookRecord(
            id=book_id,
            title=title.strip() or "未命名",
            author=author.strip(),
            source_file=source_file,
            encoding=encoding,
            status="processing",
        ).bind(root)
        record.save()
        return record

    def get(self, book_id: str) -> BookRecord | None:
        root = self.root / book_id
        path = root / "book.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict):
            return None
        return BookRecord.from_dict(data, root)

    def list(self) -> list[BookRecord]:
        records: list[BookRecord] = []
        for path in self.root.glob("*/book.json"):
            record = self.get(path.parent.name)
            if record is not None:
                records.append(record)
        records.sort(key=lambda item: item.updated_at, reverse=True)
        return records

    def delete(self, book_id: str) -> bool:
        root = self.root / book_id
        if not root.is_dir():
            return False
        import shutil

        shutil.rmtree(root)
        return True

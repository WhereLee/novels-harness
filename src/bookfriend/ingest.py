from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .library import BookRecord, Library

_CN_HEADING = re.compile(
    r"^\s*(第[0-9零一二三四五六七八九十百千万两]+[章回节卷部篇][^\n]{0,60})\s*$"
)
_EN_HEADING = re.compile(
    r"^\s*((?:Chapter|CHAPTER|Part|PART)\s+[0-9IVXLCDM]+[^\n]{0,80})\s*$"
)
_MD_HEADING = re.compile(r"^\s*#{1,3}\s+([^\n]{1,80})\s*$")

_UNSAFE_FILE = re.compile(r'[\\/:*?"<>|\s]+')


@dataclass
class ChapterDraft:
    title: str
    lines: list[str]


def detect_encoding(data: bytes) -> str:
    if data.startswith(b"\xef\xbb\xbf"):
        return "utf-8-sig"
    if data.startswith(b"\xff\xfe"):
        return "utf-16"
    if data.startswith(b"\xfe\xff"):
        return "utf-16"
    for encoding in ("utf-8", "gb18030", "utf-16"):
        try:
            data.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    return "utf-8"


def decode_text(data: bytes) -> tuple[str, str]:
    encoding = detect_encoding(data)
    text = data.decode(encoding, errors="replace")
    if encoding == "utf-8-sig":
        text = text.lstrip("\ufeff")
    return text.replace("\r\n", "\n").replace("\r", "\n"), encoding


def _heading(line: str) -> str | None:
    stripped = line.strip()
    if not stripped or len(stripped) > 100:
        return None
    if stripped.endswith(("。", "！", "？", "”", "’")):
        return None
    for pattern in (_CN_HEADING, _EN_HEADING, _MD_HEADING):
        match = pattern.match(line)
        if match:
            return match.group(1).strip().lstrip("#").strip()
    return None


def split_chapters(text: str) -> list[ChapterDraft]:
    lines = text.splitlines()
    headings = [
        (index, _heading(line))
        for index, line in enumerate(lines)
        if _heading(line)
    ]
    headings = [(index, title) for index, title in headings if title]
    if len(headings) >= 2:
        chapters: list[ChapterDraft] = []
        preface = lines[: headings[0][0]]
        if any(line.strip() for line in preface):
            chapters.append(ChapterDraft(title="序", lines=preface))
        for position, (index, title) in enumerate(headings):
            end = (
                headings[position + 1][0]
                if position + 1 < len(headings)
                else len(lines)
            )
            body = lines[index + 1 : end]
            if any(line.strip() for line in body):
                chapters.append(
                    ChapterDraft(title=title, lines=body)
                )
        if chapters:
            return chapters

    chunks: list[ChapterDraft] = []
    current: list[str] = []
    chars = 0
    for line in lines:
        current.append(line)
        chars += len(line) + 1
        if chars >= 9000:
            chunks.append(
                ChapterDraft(
                    title=f"片段 {len(chunks) + 1}",
                    lines=current,
                )
            )
            current = []
            chars = 0
    if current and any(line.strip() for line in current):
        chunks.append(
            ChapterDraft(
                title=f"片段 {len(chunks) + 1}",
                lines=current,
            )
        )
    if not chunks:
        raise ValueError("文本为空，或没有可用内容")
    return chunks


def _safe_filename(title: str, seq: int) -> str:
    cleaned = _UNSAFE_FILE.sub("_", title).strip("_")[:40]
    return f"{seq:03d}_{cleaned or 'chapter'}.txt"


def _corpus_fingerprint(raw: Path, sections: list[dict]) -> str:
    """对 manifest 与全部章节正文取指纹，用来识别语料是否被替换过。

    引用坐标 (chapter, line) 只在语料不变时有效；指纹变化后，
    历史 journal/wiki 里的坐标不再可信。
    """
    digest = hashlib.sha256()
    for section in sections:
        digest.update(str(section.get("seq", "")).encode("utf-8"))
        digest.update(b"\x1f")
        digest.update(str(section.get("file", "")).encode("utf-8"))
        digest.update(b"\x1f")
        path = raw / str(section.get("file", ""))
        try:
            digest.update(path.read_bytes())
        except OSError:
            digest.update(b"<missing>")
        digest.update(b"\x1e")
    return digest.hexdigest()[:32]


def write_book(
    library: Library,
    *,
    title: str,
    author: str,
    text: str,
    source_file: str,
    encoding: str,
) -> BookRecord:
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    chapters = split_chapters(normalized)
    record = library.create_record(
        title=title,
        author=author,
        source_file=source_file,
        encoding=encoding,
    )
    try:
        return _write_book_files(
            library,
            record,
            chapters=chapters,
            source_file=source_file,
            encoding=encoding,
        )
    except Exception:
        # 失败时不要留下 status=processing 的半成品书目，
        # 否则它会被列进书架但任何读取都会 500。
        try:
            library.delete(record.id)
        except OSError:
            pass
        raise


def _write_book_files(
    library: Library,
    record: BookRecord,
    *,
    chapters: list[ChapterDraft],
    source_file: str,
    encoding: str,
) -> BookRecord:
    raw = record.raw_root
    raw.mkdir(parents=True, exist_ok=True)
    memory = record.memory_root
    memory.mkdir(parents=True, exist_ok=True)

    sections = []
    chapter_map = []
    total_chars = 0
    for seq, chapter in enumerate(chapters, 1):
        body = "\n".join(chapter.lines).strip("\n")
        if not body:
            continue
        body += "\n"
        filename = _safe_filename(chapter.title, seq)
        (raw / filename).write_text(body, encoding="utf-8")
        sections.append(
            {
                "seq": seq,
                "kind": "chapter",
                "title": chapter.title,
                "file": filename,
                "chars": len(body),
            }
        )
        summary = " ".join(body.split())[:160]
        chapter_map.append(
            {
                "seq": seq,
                "title": chapter.title,
                "summary": summary,
            }
        )
        total_chars += len(body)

    if not sections:
        raise ValueError("切章后没有正文")

    manifest = {
        "book": record.title,
        "author": record.author,
        "source": source_file,
        "encoding": encoding,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "sections": sections,
    }
    (raw / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (memory / "chapter_map.json").write_text(
        json.dumps(chapter_map, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (memory / "characters.json").write_text("[]\n", encoding="utf-8")
    (memory / "scenes.json").write_text("[]\n", encoding="utf-8")

    record.status = "ready"
    record.chapter_count = len(sections)
    record.char_count = total_chars
    record.corpus_fingerprint = _corpus_fingerprint(raw, sections)
    record.save()
    return record


def ingest_bytes(
    library: Library,
    *,
    data: bytes,
    title: str,
    author: str = "",
    source_file: str = "",
) -> BookRecord:
    text, encoding = decode_text(data)
    return write_book(
        library,
        title=title,
        author=author,
        text=text,
        source_file=source_file,
        encoding=encoding,
    )


def ingest_file(
    library: Library,
    path: Path,
    *,
    title: str = "",
    author: str = "",
) -> BookRecord:
    data = path.read_bytes()
    return ingest_bytes(
        library,
        data=data,
        title=title or path.stem,
        author=author,
        source_file=path.name,
    )

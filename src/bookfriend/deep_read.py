from __future__ import annotations

import json
import os
import threading
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from novel_harness.llm import make_client

from .library import BookRecord
from .profile import BookProfile, build_profile, save_profile
from .usage import Usage

CHAPTER_PROMPT = """你是《{title}》的章节概写员。只根据这一章原文写概写，不引入前后章没有提供的信息。

写清楚：
- 这一章发生了什么，按时间和因果写；
- 哪个人物做了什么，人物关系有什么变化；
- 出现了哪些人物、地点、组织、术语、物品；
- 这一章推进了什么，留下了什么悬念或伏笔；
- 如果原文有不确定、残缺或版本差异，直接说明。

不要评价文笔，不要写“这一章主要讲了”这种空话，不要总结全书，不要编造原文没有的内容。
不设字数上限；宁可具体，不要为了短而漏掉关键转折。
"""

BLOCK_PROMPT = """你是《{title}》的整书阅读整理员。下面是连续若干章的概写。

把它们整理成一段更紧凑、但仍然具体的段落概写：
- 保留时间、人物、因果关系和关键转折；
- 合并重复信息，保留新出现的人物、术语、地点和伏笔；
- 不引入下面没有提供的情节；
- 不评价文笔，不写空泛总结。

不设字数上限；该长就长，不要为了短而删掉关键事件。
"""

BRIEF_PROMPT = """你是《{title}》的整书阅读助理。下面是全书的章节概写或分段概写。

请生成一份供书友 Agent 使用的“全书小抄”。它用于理解全书和选择查原文的方向，不是原文证据。

必须覆盖：
- 全书结构和主要阶段；
- 主要人物、别名、关系变化；
- 重要地点、组织、术语、武功/设定；
- 反复出现的主题、争议和作者的写法；
- 讨论边界：哪些内容涉及后文、可能剧透，哪些地方原文有残缺或版本差异；
- 适合和读者讨论的角度；
- 哪些章节/段落适合回查原文。

规则：
- 只根据提供的概写，不凭记忆补全书；
- 区分“概写明确写到的”和“你的推断”；
- 找不到就写不知道；
- 不评价文笔，不写研究报告式的一二三条；
- 不设字数上限，按全书实际需要写，不要只写前半本。
"""


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, str(default)))
    except ValueError:
        return default


class DeepReader:
    def __init__(
        self,
        record: BookRecord,
        book: Book,
        *,
        provider: ProviderConfig,
        model: ModelSpec,
        client_factory: Callable[[], Any] | None = None,
        concurrency: int | None = None,
    ):
        self.record = record
        self.book = book
        self.provider = provider
        self.model = model
        self.protocol = (
            os.environ.get("BOOKFRIEND_DEEP_READ_PROTOCOL")
            or "chat_completions"
        ).strip().lower()
        self.utility_extra = (
            {"thinking": {"type": "disabled"}}
            if "chat" in self.protocol
            else {"reasoning": {"effort": "none"}}
        )
        self.merge_max_tokens = max(
            1024,
            _env_int("BOOKFRIEND_MERGE_MAX_TOKENS", 4096),
        )
        self.brief_max_tokens = max(
            2048,
            _env_int("BOOKFRIEND_BRIEF_MAX_TOKENS", 8192),
        )
        self.client_factory = client_factory or (
            lambda: make_client(
                provider,
                model,
                protocol=self.protocol,
                fallback=False,
            )
        )
        self.concurrency = max(
            1,
            concurrency
            if concurrency is not None
            else _env_int("BOOKFRIEND_DEEP_READ_CONCURRENCY", 6),
        )
        self.merge_budget = max(
            20_000,
            _env_int("BOOKFRIEND_MERGE_INPUT_CHARS", 40_000),
        )
        self.started = time.monotonic()
        self._lock = threading.Lock()
        self._usage_lock = threading.Lock()
        self._heartbeat_stop = threading.Event()
        self.usage = Usage()
        self.total_chapters = len(book.chapters())
        self.summaries_dir = record.summaries_dir
        self.blocks_dir = self.summaries_dir / "blocks"
        self.summaries_dir.mkdir(parents=True, exist_ok=True)

    def _progress(self, **fields: Any) -> None:
        with self._lock:
            progress = dict(self.record.progress or {})
            progress.update(fields)
            progress["heartbeat_at"] = _now()
            progress["elapsed_ms"] = int(
                (time.monotonic() - self.started) * 1000
            )
            progress.setdefault("started_at", _now())
            self.record.progress = progress
            self.record.save()

    def _heartbeat_loop(self) -> None:
        while not self._heartbeat_stop.wait(10.0):
            with self._lock:
                progress = dict(self.record.progress or {})
                progress["heartbeat_at"] = _now()
                progress["elapsed_ms"] = int(
                    (time.monotonic() - self.started) * 1000
                )
                self.record.progress = progress
                try:
                    self.record.save()
                except OSError:
                    pass

    def _add_usage(self, response: Any) -> None:
        with self._usage_lock:
            self.usage.add(response)

    def _chapter_path(self, seq: int) -> Path:
        return self.summaries_dir / f"{seq:03d}.json"

    def _load_done(self, seq: int) -> dict[str, Any] | None:
        path = self._chapter_path(seq)
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if (
            isinstance(data, dict)
            and data.get("status") == "done"
            and str(data.get("summary", "")).strip()
        ):
            return data
        return None

    @staticmethod
    def _write_json(path: Path, data: dict[str, Any]) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        temp = path.with_suffix(path.suffix + ".tmp")
        temp.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )
        temp.replace(path)

    def _summarize_chapter(self, seq: int, title: str, text: str) -> dict[str, Any]:
        if not text.strip():
            raise ValueError("章节正文为空")
        client = self.client_factory()
        response = client.chat(
            [
                {
                    "role": "system",
                    "content": CHAPTER_PROMPT.replace(
                        "{title}", self.record.title
                    ),
                },
                {
                    "role": "user",
                    "content": f"章节：{title}\n\n{text}",
                },
            ],
            temperature=0.2,
            extra_body=self.utility_extra,
            on_delta=lambda _text: None,
        )
        self._add_usage(response)
        summary = response.content.strip()
        if not summary:
            raise RuntimeError("模型没有返回章节概写")
        data = {
            "seq": seq,
            "title": title,
            "summary": summary,
            "chars": len(summary),
            "status": "done",
            "created_at": _now(),
        }
        self._write_json(self._chapter_path(seq), data)
        return data

    def _chapter_worker(
        self,
        seq: int,
        title: str,
        text: str,
    ) -> dict[str, Any]:
        try:
            return self._summarize_chapter(seq, title, text)
        except Exception as exc:  # noqa: BLE001 - one chapter must not kill the book
            data = {
                "seq": seq,
                "title": title,
                "summary": "",
                "chars": 0,
                "status": "error",
                "error": f"{type(exc).__name__}: {exc}"[:500],
                "created_at": _now(),
            }
            self._write_json(self._chapter_path(seq), data)
            return data

    @staticmethod
    def _source_seqs(items: list[dict[str, Any]]) -> list[int]:
        out: list[int] = []
        for item in items:
            if isinstance(item.get("source_seqs"), list):
                out.extend(
                    int(seq) for seq in item["source_seqs"]
                )
            elif item.get("seq") is not None:
                out.append(int(item["seq"]))
        return sorted(set(out))

    def _load_block(
        self,
        level: int,
        index: int,
        items: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        path = self.blocks_dir / f"L{level}_{index:03d}.json"
        if not path.is_file():
            return None
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return None
        if not isinstance(data, dict) or not str(
            data.get("summary", "")
        ).strip():
            return None
        expected = self._source_seqs(items)
        actual = sorted(
            int(seq) for seq in data.get("source_seqs", [])
        )
        return data if expected == actual else None

    def _summarize_group(
        self,
        level: int,
        index: int,
        items: list[dict[str, Any]],
    ) -> dict[str, Any]:
        client = self.client_factory()
        body = "\n\n".join(
            f"## {item['title']}\n{item['summary']}" for item in items
        )
        response = client.chat(
            [
                {
                    "role": "system",
                    "content": BLOCK_PROMPT.replace(
                        "{title}", self.record.title
                    ),
                },
                {"role": "user", "content": body},
            ],
            temperature=0.2,
            max_tokens=self.merge_max_tokens,
            extra_body=self.utility_extra,
            on_delta=lambda _text: None,
        )
        self._add_usage(response)
        summary = response.content.strip()
        if not summary:
            raise RuntimeError("模型没有返回段落概写")
        data = {
            "level": level,
            "index": index,
            "title": f"第 {level} 层段落 {index}",
            "summary": summary,
            "chars": len(summary),
            "source_seqs": self._source_seqs(items),
            "created_at": _now(),
        }
        path = self.blocks_dir / f"L{level}_{index:03d}.json"
        self._write_json(path, data)
        return data

    def _group(self, items: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
        groups: list[list[dict[str, Any]]] = []
        current: list[dict[str, Any]] = []
        size = 0
        for item in items:
            item_size = len(str(item.get("summary", ""))) + 80
            if current and size + item_size > self.merge_budget:
                groups.append(current)
                current = []
                size = 0
            current.append(item)
            size += item_size
        if current:
            groups.append(current)
        return groups

    def _reduce_to_brief(
        self, items: list[dict[str, Any]]
    ) -> str:
        level = 1
        current = list(items)
        while (
            sum(len(str(item.get("summary", ""))) for item in current)
            > self.merge_budget
            and len(current) > 1
        ):
            groups = self._group(current)
            self._progress(
                phase="merge",
                message="正在合并章节概写",
                detail=f"第 {level} 层，共 {len(groups)} 组",
                completed=len(items),
                total=self.total_chapters,
            )
            next_items: list[dict[str, Any] | None] = [None] * len(groups)
            finished = 0
            pending: list[tuple[int, list[dict[str, Any]]]] = []
            for index, group in enumerate(groups, 1):
                existing = self._load_block(level, index, group)
                if existing is not None:
                    next_items[index - 1] = existing
                    finished += 1
                else:
                    pending.append((index, group))
            if finished:
                self._progress(
                    phase="merge",
                    message="正在合并章节概写",
                    detail=(
                        f"第 {level} 层，复用 {finished} 组已完成结果"
                    ),
                    completed=len(items),
                    total=self.total_chapters,
                )
            workers = min(self.concurrency, max(1, len(pending)))
            if pending:
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    futures = {
                        pool.submit(
                            self._summarize_group, level, index, group
                        ): index
                        for index, group in pending
                    }
                    for future in as_completed(futures):
                        index = futures[future]
                        try:
                            next_items[index - 1] = future.result()
                        except Exception as exc:  # noqa: BLE001
                            raise RuntimeError(
                                f"第 {level} 层第 {index} 组合并失败："
                                f"{type(exc).__name__}: {exc}"
                            ) from exc
                        finished += 1
                        self._progress(
                            phase="merge",
                            message="正在合并章节概写",
                            detail=(
                                f"第 {level} 层，"
                                f"{finished}/{len(groups)} 组完成"
                            ),
                            completed=len(items),
                            total=self.total_chapters,
                        )
            current = [
                item for item in next_items if item is not None
            ]
            level += 1

        self._progress(
            phase="brief",
            message="正在生成全书小抄",
            detail=f"基于 {len(items)} 章概写",
            completed=len(items),
            total=self.total_chapters,
        )
        body = "\n\n".join(
            f"## {item['title']}\n{item['summary']}" for item in current
        )
        client = self.client_factory()
        response = client.chat(
            [
                {
                    "role": "system",
                    "content": BRIEF_PROMPT.replace(
                        "{title}", self.record.title
                    ),
                },
                {"role": "user", "content": body},
            ],
            temperature=0.2,
            max_tokens=self.brief_max_tokens,
            extra_body=self.utility_extra,
            on_delta=lambda _text: None,
        )
        self._add_usage(response)
        brief = response.content.strip()
        if not brief:
            raise RuntimeError("模型没有返回全书小抄")
        return brief

    def run(self) -> dict[str, Any]:
        heartbeat = threading.Thread(
            target=self._heartbeat_loop,
            name="deep-read-heartbeat",
            daemon=True,
        )
        heartbeat.start()
        try:
            return self._run()
        finally:
            self._heartbeat_stop.set()
            heartbeat.join(timeout=1.0)

    def _run(self) -> dict[str, Any]:
        chapters = self.book.chapters()
        total = len(chapters)
        if not total:
            raise RuntimeError("这本书没有可读章节")
        self._progress(
            phase="chapter_summary",
            message="正在逐章概写",
            detail="准备开始",
            completed=0,
            total=total,
            failed=0,
            started_at=_now(),
        )

        sections = {
            int(section.seq or 0): section for section in chapters
        }
        done: list[dict[str, Any]] = []
        pending: list[tuple[int, str, str]] = []
        for seq, section in sections.items():
            existing = self._load_done(seq)
            if existing is not None:
                done.append(existing)
                continue
            text = "\n".join(self.book.lines(section))
            pending.append((seq, section.title, text))
        self._progress(
            phase="chapter_summary",
            message="正在逐章概写",
            detail=f"已有 {len(done)} 章，待处理 {len(pending)} 章",
            completed=len(done),
            total=total,
            failed=0,
        )

        completed = len(done)
        failed = 0
        if pending:
            with ThreadPoolExecutor(
                max_workers=self.concurrency
            ) as pool:
                futures = {
                    pool.submit(
                        self._chapter_worker, seq, title, text
                    ): (seq, title)
                    for seq, title, text in pending
                }
                for future in as_completed(futures):
                    seq, title = futures[future]
                    data = future.result()
                    if data.get("status") == "done":
                        done.append(data)
                        completed += 1
                    else:
                        failed += 1
                    self._progress(
                        phase="chapter_summary",
                        message="正在逐章概写",
                        detail=(
                            f"刚完成第 {seq} 章《{title}》"
                            if data.get("status") == "done"
                            else f"第 {seq} 章概写失败，继续其他章节"
                        ),
                        completed=completed,
                        total=total,
                        failed=failed,
                    )

        done.sort(key=lambda item: int(item.get("seq", 0)))
        if not done:
            raise RuntimeError("所有章节概写都失败了")

        self._progress(
            phase="merge",
            message="正在合并全书概写",
            detail=f"{len(done)} 章概写，失败 {failed} 章",
            completed=len(done),
            total=total,
            failed=failed,
        )
        brief = self._reduce_to_brief(done)
        self.record.book_brief_path.write_text(
            brief.rstrip() + "\n", encoding="utf-8"
        )

        self._progress(
            phase="profile",
            message="正在整理阅读档案",
            detail="基于全书小抄",
            completed=total,
            total=total,
            failed=failed,
        )
        try:
            profile = build_profile(
                self.client_factory(),
                self.book,
                title=self.record.title,
                author=self.record.author,
                sample=brief,
                usage=self.usage,
                stream=True,
                extra_body=self.utility_extra,
            )
        except Exception:
            profile = BookProfile(
                title=self.record.title,
                author=self.record.author,
                confidence="low",
                overlay="全书小抄已经生成，但结构化档案整理失败。",
            )
        if failed:
            profile.boundaries.append(
                f"有 {failed} 章概写失败，全书小抄可能缺少这些章节。"
            )
            if not profile.overlay:
                profile.overlay = (
                    "全书概写不完整；涉及缺失章节时应回原文核实。"
                )
        save_profile(self.record.profile_path, profile)
        self.record.profile_version = max(
            1, self.record.profile_version + 1
        )
        self.record.status = "ready"
        self.record.error = (
            f"{failed} 章概写失败；其余章节已完成。"
            if failed
            else ""
        )
        self._progress(
            phase="ready",
            message="全书阅读完成",
            detail=(
                f"{total} 章，失败 {failed} 章"
                if failed
                else f"{total} 章"
            ),
            completed=total,
            total=total,
            failed=failed,
        )
        (self.record.root / "deep_read_usage.json").write_text(
            json.dumps(self.usage.as_dict(), ensure_ascii=False, indent=2)
            + "\n",
            encoding="utf-8",
        )
        self.record.save()
        return {
            "brief": brief,
            "completed": total,
            "failed": failed,
            "summaries": len(done),
            "usage": self.usage.as_dict(),
        }


def run_deep_read(
    record: BookRecord,
    book: Book,
    *,
    provider: ProviderConfig,
    model: ModelSpec,
    client_factory: Callable[[], Any] | None = None,
    concurrency: int | None = None,
) -> dict[str, Any]:
    return DeepReader(
        record,
        book,
        provider=provider,
        model=model,
        client_factory=client_factory,
        concurrency=concurrency,
    ).run()

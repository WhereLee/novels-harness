from __future__ import annotations

import json
import re
from typing import Any

from pathlib import Path

from novel_harness.book import Book
from .harness.llm.compat import ChatClient

from .memory import BookMemory
from .usage import Usage

_CHAPTER_RE = re.compile(r"第\s*(\d+)\s*章")
_QUOTED_RE = re.compile(r"[“\"「]([^”\"」\n]{4,})[”\"」]")
_CLAIM_RE = re.compile(
    r"(第\s*\d+\s*章|传信|密信|遗书|革书|书信|手笔|所杀|杀的|"
    r"自刎|烧了|偷了|交给|送给|打断|逐出|救|杀|死在|死于|"
    r"写的|说道|告诉|让|派|抢|藏|守城)"
)

_KEYWORDS = (
    "传信",
    "密信",
    "遗书",
    "革书",
    "书信",
    "手笔",
    "所杀",
    "杀的",
    "自刎",
    "烧了",
    "偷了",
    "交给",
    "送给",
    "打断",
    "逐出",
    "死在",
    "死于",
    "写的",
    "守城",
)

_CLAIM_PROMPT = """你是原文归属校对员。只判断 claim 里的“谁做了什么 / 在哪一章”是否被 snippets 支持。

规则：
- 只根据 snippets，不凭记忆补充。
- snippets 显示的是另一个人、另一封信、另一章，判 contradicted。
- snippets 不足以判断，判 unverified，不要猜。
- 不要评价文风，不要扩展观点。

只输出一个 JSON 对象：
{"status":"supported|contradicted|unverified",
 "correction":"contradicted 时写一句最小修正；其他状态为空",
 "evidence":"一句 snippet 依据"}
"""


class ClaimChecker:
    """Cheap attribution check: local retrieval plus one judge call per claim."""

    def __init__(
        self,
        client: ChatClient,
        book: Book,
        usage: Usage,
        memory_root: Path | None = None,
    ):
        self.client = client
        self.book = book
        self.usage = usage
        memory = BookMemory(memory_root) if memory_root else None
        names: set[str] = set()
        for item in (memory.characters if memory else []):
            name = str(item.get("name", "")).strip()
            if len(name) >= 2:
                names.add(name)
            for alias in item.get("aliases", []):
                alias = str(alias).strip()
                if len(alias) >= 2:
                    names.add(alias)
        self.names = sorted(names, key=len, reverse=True)

    def extract_claims(
        self,
        answer: str,
        *,
        max_claims: int | None = None,
    ) -> list[dict[str, Any]]:
        current_chapter: int | None = None
        candidates: list[dict[str, Any]] = []
        for sentence in re.split(r"(?<=[。！？!?])\s*", answer.replace("\n", " ")):
            sentence = sentence.strip()
            if not sentence or sentence.startswith("你"):
                continue
            if sentence.endswith("？") or sentence.endswith("?"):
                continue
            match = _CHAPTER_RE.search(sentence)
            if match:
                current_chapter = int(match.group(1))
            if len(sentence) < 12 or not _CLAIM_RE.search(sentence):
                continue
            names = [name for name in self.names if name in sentence]
            score = (2 if current_chapter else 0) + len(names)
            if "原文" in sentence:
                score += 1
            if not current_chapter and not names:
                continue
            candidates.append(
                {
                    "text": sentence,
                    "chapter": current_chapter,
                    "names": names,
                    "score": score,
                }
            )
        candidates.sort(key=lambda item: -int(item["score"]))
        out: list[dict[str, Any]] = []
        seen: set[str] = set()
        for candidate in candidates:
            text = str(candidate["text"])
            if text in seen:
                continue
            seen.add(text)
            out.append(candidate)
            if max_claims is not None and len(out) >= max_claims:
                break
        return out

    @staticmethod
    def _ngrams(text: str, *, min_len: int = 4, max_len: int = 6) -> list[str]:
        out: list[str] = []
        for chunk in re.findall(r"[\u4e00-\u9fff]{4,}", text):
            for size in range(min_len, max_len + 1):
                for start in range(0, len(chunk) - size + 1):
                    term = chunk[start : start + size]
                    if term not in out:
                        out.append(term)
        return out[:200]

    def _terms(self, text: str) -> list[str]:
        terms: list[str] = []
        for quoted in _QUOTED_RE.findall(text):
            terms.append(quoted)
        for keyword in _KEYWORDS:
            if keyword in text:
                terms.append(keyword)
        terms.extend(self._ngrams(text))
        for name in self.names:
            if name in text:
                terms.append(name)
        out: list[str] = []
        seen: set[str] = set()
        for term in terms:
            if term in seen:
                continue
            seen.add(term)
            out.append(term)
        return out

    def _snippets(self, claim: dict[str, Any]) -> list[str]:
        chapter = claim.get("chapter")
        snippets: list[str] = []
        missing: list[str] = []
        seen: set[tuple[Any, Any]] = set()
        for term in self._terms(str(claim["text"])):
            if chapter is not None:
                result = self.book.search_chapter(
                    int(chapter),
                    re.escape(term),
                    max_hits=200,
                )
                hits = result.get("hits", [])
            else:
                result = self.book.search(re.escape(term), max_hits=100)
                hits = result.get("hits", [])
            if not hits:
                if chapter is not None:
                    missing.append(term)
                continue
            for hit in hits[:10]:
                key = (hit.get("chapter"), hit.get("line"))
                if key in seen:
                    continue
                seen.add(key)
                line = int(hit.get("line", 1))
                context = self.book.read(
                    int(hit["chapter"]),
                    start=max(1, line - 1),
                    end=line + 1,
                )
                text = str(context.get("text", hit.get("text", "")))
                snippets.append(
                    f"第{hit['chapter']}章 line {line - 1}-{line + 1}:\n{text}"
                )
            if len(snippets) >= 20:
                break
        if not snippets and chapter is not None:
            snippets.extend(
                f"（第{chapter}章未检索到“{term}”）"
                for term in missing[:10]
            )
        return snippets[:20]

    def check(
        self,
        answer: str,
        *,
        max_claims: int | None = None,
    ) -> list[dict[str, Any]]:
        results: list[dict[str, Any]] = []
        for claim in self.extract_claims(answer, max_claims=max_claims):
            snippets = self._snippets(claim)
            if not snippets:
                continue
            results.append(self._judge(claim, snippets))
        return results

    def _judge(
        self,
        claim: dict[str, Any],
        snippets: list[str],
    ) -> dict[str, Any]:
        payload = {
            "claim": claim["text"],
            "chapter": claim.get("chapter"),
            "snippets": snippets,
        }
        try:
            response = self.client.chat(
                [
                    {"role": "system", "content": _CLAIM_PROMPT},
                    {
                        "role": "user",
                        "content": json.dumps(payload, ensure_ascii=False),
                    },
                ],
                temperature=0.0,
            )
        except Exception as exc:  # noqa: BLE001 - claim check is best-effort
            return {
                "claim": claim["text"],
                "chapter": claim.get("chapter"),
                "status": "unverified",
                "correction": "",
                "evidence": f"judge 调用失败：{type(exc).__name__}: {exc}"[:300],
            }
        self.usage.add(response)
        data = self._parse(response.content)
        status = str(data.get("status", "")).lower() if data else ""
        if status not in ("supported", "contradicted", "unverified"):
            status = "unverified"
        return {
            "claim": claim["text"],
            "chapter": claim.get("chapter"),
            "status": status,
            "correction": str(data.get("correction", "")).strip()
            if data
            else "",
            "evidence": str(data.get("evidence", "")).strip()
            if data
            else "",
        }

    @staticmethod
    def _parse(content: str) -> dict[str, Any] | None:
        start = content.find("{")
        end = content.rfind("}")
        if start < 0 or end <= start:
            return None
        try:
            data = json.loads(content[start : end + 1])
        except json.JSONDecodeError:
            return None
        return data if isinstance(data, dict) else None

    @staticmethod
    def format_note(results: list[dict[str, Any]]) -> str:
        corrections = [
            str(result.get("correction", "")).strip()
            for result in results
            if result.get("status") == "contradicted"
            and str(result.get("correction", "")).strip()
        ]
        if not corrections:
            return ""
        return "\n\n（校正：" + "；".join(corrections) + "）"

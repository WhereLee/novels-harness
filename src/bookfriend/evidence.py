from __future__ import annotations

import hashlib
from dataclasses import dataclass, replace
from typing import Any, Iterable

_QUOTE_MARKS = str.maketrans("", "", "“”‘’\"'「」『』")


def normalize_quote(text: str) -> str:
    """Normalize a quote for containment checks.

    Whitespace and quote marks are noise for matching: a model may quote the
    same passage with different punctuation, and the corpus may wrap lines.
    """

    return "".join(str(text or "").split()).translate(_QUOTE_MARKS)


def quote_hash(text: str) -> str:
    return hashlib.sha1(normalize_quote(text).encode("utf-8")).hexdigest()[:16]


@dataclass(frozen=True)
class EvidenceSpan:
    """A piece of original text observed during one turn.

    ``kind`` is intentionally about provenance, not display:
    - ``read``: returned by read_chapter
    - ``search``: returned by search_text
    - ``quoted``: a search/read span that the final answer actually quoted
    - ``external``: reserved for web/external material
    """

    chapter: int
    start: int
    end: int
    text: str
    kind: str = "observed"
    title: str = ""

    def key(self) -> str:
        return f"{self.chapter}:{self.start}-{self.end}:{quote_hash(self.text)}"

    def to_citation(self, *, text_limit: int | None = None) -> dict[str, Any]:
        text = self.text
        if text_limit is not None and len(text) > text_limit:
            text = text[: max(0, text_limit - 1)] + "…"
        return {
            "chapter": self.chapter,
            "title": self.title,
            "line": self.start,
            "text": text,
            "kind": self.kind,
            "quote_hash": quote_hash(self.text),
        }


def _as_int(value: Any, default: int = 0) -> int:
    try:
        return int(value)
    except (TypeError, ValueError):
        return default


def spans_from_observation(
    name: str,
    args: dict[str, Any],
    observation: Any,
) -> list[EvidenceSpan]:
    """Extract observable original-text spans from one tool result."""

    if not isinstance(observation, dict):
        return []
    if name == "read_chapter":
        chapter = _as_int(args.get("chapter"))
        start = max(
            1,
            _as_int(
                observation.get("start"),
                _as_int(args.get("start"), 1),
            ),
        )
        text = observation.get("text")
        if not chapter or not isinstance(text, str) or not text.strip():
            return []
        end = max(start, _as_int(observation.get("end"), start))
        return [
            EvidenceSpan(
                chapter=chapter,
                start=start,
                end=end,
                text=text,
                kind="read",
                title=str(observation.get("title", "")),
            )
        ]
    if name == "search_text":
        hits = observation.get("hits")
        if not isinstance(hits, list):
            return []
        out: list[EvidenceSpan] = []
        for hit in hits:
            if not isinstance(hit, dict):
                continue
            chapter = _as_int(hit.get("chapter"))
            line = _as_int(hit.get("line"))
            text = hit.get("text")
            if not chapter or not line or not isinstance(text, str) or not text:
                continue
            out.append(
                EvidenceSpan(
                    chapter=chapter,
                    start=line,
                    end=line,
                    text=text,
                    kind="search",
                    title=str(hit.get("title", "")),
                )
            )
        return out
    return []


def spans_from_tool_trace(tool_trace: Iterable[dict[str, Any]]) -> list[EvidenceSpan]:
    spans: list[EvidenceSpan] = []
    for item in tool_trace:
        if not isinstance(item, dict):
            continue
        spans.extend(
            spans_from_observation(
                str(item.get("tool", "")),
                item.get("args") if isinstance(item.get("args"), dict) else {},
                item.get("observation"),
            )
        )
    return spans


def _number_and_body(line: str) -> tuple[int | None, str]:
    head, sep, body = line.lstrip().partition("\t")
    if sep and head.isdigit():
        return int(head), body
    return None, line


def _quoted_line_spans(
    span: EvidenceSpan,
    normalized_quotes: list[str],
) -> list[EvidenceSpan]:
    """Point read citations at the quoted line(s), not the read range start."""

    if span.kind != "read":
        return []
    lines: list[tuple[int, str, str]] = []
    for line in span.text.splitlines():
        line_no, body = _number_and_body(line)
        if line_no is None:
            continue
        lines.append((line_no, normalize_quote(body), line))
    if not lines:
        return []

    out: list[EvidenceSpan] = []
    seen: set[tuple[int, int]] = set()
    for quote in normalized_quotes:
        if not quote:
            continue
        for start in range(len(lines)):
            combined = ""
            for end in range(start, min(len(lines), start + 40)):
                combined += lines[end][1]
                if quote in combined:
                    key = (lines[start][0], lines[end][0])
                    if key not in seen:
                        seen.add(key)
                        out.append(
                            replace(
                                span,
                                start=key[0],
                                end=key[1],
                                text="\n".join(
                                    item[2]
                                    for item in lines[start : end + 1]
                                ),
                                kind="quoted",
                            )
                        )
                    break
                if len(combined) > len(quote) + 120:
                    break
    return out


def mark_quoted(
    spans: Iterable[EvidenceSpan],
    quotes: Iterable[str],
) -> list[EvidenceSpan]:
    normalized_quotes = [
        normalize_quote(quote)
        for quote in quotes
        if normalize_quote(quote)
    ]
    if not normalized_quotes:
        return list(spans)
    out: list[EvidenceSpan] = []
    for span in spans:
        localized = _quoted_line_spans(span, normalized_quotes)
        if localized:
            out.extend(localized)
            continue
        text = normalize_quote(span.text)
        if any(quote in text for quote in normalized_quotes):
            out.append(replace(span, kind="quoted"))
        else:
            out.append(span)
    return out


def citations_from_spans(
    spans: Iterable[EvidenceSpan],
    *,
    text_limit: int | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    quoted_lines: set[tuple[int, int]] = set()
    for span in spans:
        key = span.key()
        if key in seen:
            continue
        if span.kind == "quoted":
            line_key = (span.chapter, span.start)
            if line_key in quoted_lines:
                continue
            quoted_lines.add(line_key)
        seen.add(key)
        out.append(span.to_citation(text_limit=text_limit))
        if limit is not None and len(out) >= limit:
            break
    return out

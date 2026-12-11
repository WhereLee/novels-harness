from __future__ import annotations

import time
from typing import Any

from bookfriend.agent import BookFriendAgent
from bookfriend.claims import ClaimChecker
from bookfriend.usage import Usage
from bookfriend.harness.llm.compat import LLMResponse


class FakeBook:
    def full_text(self) -> str:
        return ""

    def search_chapter(
        self,
        seq: int,
        pattern: str,
        max_hits: int = 50,
    ) -> dict[str, Any]:
        return self.search(pattern, max_hits=max_hits)

    def search(self, pattern: str, max_hits: int = 20) -> dict[str, Any]:
        if "遗书" in pattern:
            return {"hits": []}
        if "成吉思汗" in pattern or "黄蓉" in pattern:
            return {
                "hits": [
                    {
                        "chapter": 40,
                        "line": 226,
                        "text": "革上刻字：我师南攻，将袭襄阳。",
                    }
                ]
            }
        return {"hits": []}

    def read(
        self,
        chapter: int,
        start: int = 1,
        end: int | None = None,
    ) -> dict[str, Any]:
        return {
            "text": (
                "  225\t那皮革卷成的小筒\n"
                "  226\t革上刻字：我师南攻，将袭襄阳\n"
                "  227\t郭靖一见，即知是华筝公主的手笔"
            )
        }


class FakeJudgeClient:
    def __init__(self, content: str):
        self.content = content
        self.calls: list[list[dict[str, Any]]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls.append(messages)
        return LLMResponse(
            content=self.content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=100,
            completion_tokens=20,
            finish_reason="stop",
        )


def make_checker(content: str) -> tuple[ClaimChecker, FakeJudgeClient]:
    client = FakeJudgeClient(content)
    checker = ClaimChecker(client, FakeBook(), Usage())  # type: ignore[arg-type]
    return checker, client


def test_extract_claims_keeps_chapter_context() -> None:
    checker, _ = make_checker("{}")
    claims = checker.extract_claims(
        "第40章里，黄蓉从成吉思汗的遗书里拆出情报。"
        "郭靖随后赶赴襄阳守城。你觉得呢？"
    )

    assert claims
    assert claims[0]["chapter"] == 40
    assert "遗书" in claims[0]["text"]


def test_claim_checker_reports_contradiction_and_note() -> None:
    checker, client = make_checker(
        '{"status":"contradicted",'
        '"correction":"是华筝传信，不是成吉思汗的遗书",'
        '"evidence":"第40章：郭靖一见，即知是华筝公主的手笔"}'
    )
    results = checker.check(
        "第40章里，黄蓉从成吉思汗的遗书里拆出情报。"
    )

    assert results
    assert results[0]["status"] == "contradicted"
    assert "华筝" in results[0]["correction"]
    assert "华筝传信" in checker.format_note(results)
    assert len(client.calls) == 1


def test_claim_checker_supported_has_no_note() -> None:
    checker, _ = make_checker(
        '{"status":"supported","correction":"","evidence":"第40章原文"}'
    )
    results = checker.check("第40章里，郭靖在襄阳守城。")

    assert results
    assert results[0]["status"] == "supported"
    assert checker.format_note(results) == ""


def test_finalize_adds_claim_note(monkeypatch: Any) -> None:
    class FakeChecker:
        def __init__(self, *args: Any, **kwargs: Any):
            pass

        def check(self, answer: str, **kwargs: Any) -> list[dict[str, Any]]:
            return [
                {
                    "claim": "郭靖在襄阳守城",
                    "status": "contradicted",
                    "correction": "修正",
                    "evidence": "原文",
                }
            ]

        @staticmethod
        def format_note(results: list[dict[str, Any]]) -> str:
            return "\n\n（校正：修正）"

    monkeypatch.setattr("bookfriend.agent.ClaimChecker", FakeChecker)
    agent = BookFriendAgent.__new__(BookFriendAgent)
    agent.book = FakeBook()  # type: ignore[assignment]
    agent.client = object()  # type: ignore[assignment]
    result = agent._finalize(
        "郭靖守襄阳吗？",
        "郭靖在襄阳守城。",
        "ok",
        time.monotonic(),
        Usage(),
        [],
        None,  # type: ignore[arg-type]
        False,
        claim_check=True,
    )

    assert "（校正：修正）" in result.answer
    assert any(
        event.get("event") == "claim_check" for event in result.trace
    )


def test_claim_checker_unverified_is_not_a_note() -> None:
    checker, _ = make_checker(
        '{"status":"unverified","correction":"","evidence":"证据不足"}'
    )
    results = checker.check("第40章里，黄蓉从成吉思汗的遗书里拆出情报。")

    assert results
    assert results[0]["status"] == "unverified"
    assert checker.format_note(results) == ""

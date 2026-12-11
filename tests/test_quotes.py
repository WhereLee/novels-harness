from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from bookfriend.agent import BookFriendAgent, _wants_first_appearance
from bookfriend.usage import Usage
from novel_harness.book import Book
from novel_harness.config import ModelSpec, ProviderConfig
from bookfriend.harness.llm.compat import LLMResponse, ToolCall


class FakeBook:
    def full_text(self) -> str:
        return (
            "他早已自恨当年太过心急躁怒，重罚了四名无辜的弟子，"
            "近年来潜心创出这旋风扫叶腿的内功秘诀，便是想去传给四名弟子。"
            "那也未必尽然，这是教而不明其法，学而不得其道。"
        )


def make_agent() -> BookFriendAgent:
    agent = BookFriendAgent.__new__(BookFriendAgent)
    agent.book = FakeBook()  # type: ignore[assignment]
    return agent


def test_first_appearance_detection() -> None:
    assert _wants_first_appearance("黄蓉第一次出场在第几章？")
    assert _wants_first_appearance("黄蓉初登场是哪一章")
    assert _wants_first_appearance("郭靖首次出现时在做什么")
    assert not _wants_first_appearance("黄蓉为什么离家出走")
    assert not _wants_first_appearance("郭靖第一次见到洪七公是哪一章")


def test_unverified_quotes_flags_missing_long_quote() -> None:
    agent = make_agent()
    answer = (
        "原文说“他早已自恨当年太过心急躁怒”，"
        "又说他“从来没有把弟子的死活放在心上”。"
    )

    assert agent._unverified_quotes(answer) == [
        "从来没有把弟子的死活放在心上"
    ]


def test_unverified_quotes_allows_ellipsis_and_short_quotes() -> None:
    agent = make_agent()

    assert agent._unverified_quotes(
        "原文说“他早已自恨……重罚了四名无辜的弟子”。"
    ) == []
    assert agent._unverified_quotes("他说“干甚么”。") == []


def test_unverified_quotes_ignores_uncued_emphasis_spans() -> None:
    agent = make_agent()
    answer = (
        '他的"师面：先试了陆冠英的武功家数，然后一句"'
        '，以及注意这个"自己闭门生气，四个弟子白断了腿"'
    )

    assert agent._unverified_quotes(answer) == []


def test_unverified_quotes_ignores_nested_quote_marks() -> None:
    agent = make_agent()
    answer = (
        "原文说“他早已自恨当年太过心急躁怒，重罚了四名无辜的弟子，"
        "近年来潜心创出这'旋风扫叶腿'的内功秘诀，便是想去传给四名弟子”。"
    )

    assert agent._unverified_quotes(answer) == []


def test_unverified_quotes_skips_short_said_spans() -> None:
    agent = make_agent()
    answer = '他说"配当师父但严重失格过的人"。'

    assert agent._unverified_quotes(answer) == []


def test_unverified_quotes_flags_misquote_after_look() -> None:
    agent = make_agent()
    answer = '马钰都看出"教而不明其法，学而不明其窍"。'

    assert agent._unverified_quotes(answer) == [
        "教而不明其法，学而不明其窍"
    ]


def test_unverified_quotes_allows_accurate_quote_after_look() -> None:
    agent = make_agent()
    answer = '马钰说"教而不明其法，学而不得其道"。'

    assert agent._unverified_quotes(answer) == []


def test_unverified_quotes_flags_short_said_misquote() -> None:
    agent = make_agent()
    answer = '他最后说出"我学武功，是要杀尽天下恶人"。'

    assert agent._unverified_quotes(answer) == [
        "我学武功，是要杀尽天下恶人"
    ]


def test_unverified_quotes_ignores_user_restatement() -> None:
    agent = make_agent()
    answer = '你说的是"自私的暴君、对弟子狠、不配当师父"。'

    assert agent._unverified_quotes(answer) == []


def test_unverified_quotes_ignores_user_quote_with_colon() -> None:
    agent = make_agent()
    answer = '你说：“自私的暴君、对弟子狠、不配当师父”。'

    assert agent._unverified_quotes(answer) == []


def test_unverified_quotes_ignores_mispaired_span() -> None:
    agent = make_agent()
    answer = '你可以说"——但这不是原文引文，只是一个错配的段落"。'

    assert agent._unverified_quotes(answer) == []


def test_unverified_quotes_accepts_source_line_preamble() -> None:
    agent = make_agent()
    answer = '原文（第19章第207行）：“他早已自恨当年太过心急躁怒”。'

    assert agent._unverified_quotes(answer) == []


def test_unverified_quotes_ignores_external_context() -> None:
    agent = make_agent()
    answer = "《神雕侠侣》里他说“这是另一本书的长引文内容”。"

    assert agent._unverified_quotes(answer) == []


def test_unquoted_source_cue_stops_at_quote_and_does_not_grab_narration() -> None:
    agent = make_agent()
    answer = '原文：“自古道：穷人无棒被犬欺”，黄蓉随即领悟。'

    assert agent._unverified_quotes(answer) == [
        "自古道：穷人无棒被犬欺"
    ]


def test_unverified_quotes_ignores_own_judgement_labelled_non_source() -> None:
    agent = make_agent()
    answer = (
        "**我的判断（非原文）**：“论关键程度，这一场比她出场、吃饭"
        "之类的场景在结构上更重。”"
    )

    assert agent._unverified_quotes(answer) == []


def test_mark_unverified_quotes_does_not_quote_labels() -> None:
    agent = make_agent()
    marked = agent._mark_unverified_quotes(
        "原文说“从来没有把弟子的死活放在心上”。",
        ["从来没有把弟子的死活放在心上"],
    )

    assert agent._unverified_quotes(marked) == []


def test_mark_unverified_quotes_removes_quotes_and_adds_note() -> None:
    agent = make_agent()
    answer = "原文说“从来没有把弟子的死活放在心上”。"

    marked = agent._mark_unverified_quotes(
        answer,
        ["从来没有把弟子的死活放在心上"],
    )

    assert "“从来没有把弟子的死活放在心上”" not in marked
    assert "从来没有把弟子的死活放在心上" in marked
    assert "这句我没在原文里核到" in marked


def test_strip_sycophantic_opener() -> None:
    assert (
        BookFriendAgent._strip_sycophantic_opener(
            "你说得对，这一层我接受。"
        )
        == "这一层我接受。"
    )
    assert (
        BookFriendAgent._strip_sycophantic_opener(
            "**你说得对**：这一层我接受。"
        )
        == "这一层我接受。"
    )
    assert (
        BookFriendAgent._strip_sycophantic_opener(
            "我上一轮说得不够，现在补上。"
        )
        == "现在补上。"
    )
    assert (
        BookFriendAgent._strip_sycophantic_opener("不是。他只是慢。")
        == "不是。他只是慢。"
    )
    assert (
        BookFriendAgent._strip_sycophantic_opener(
            "你说得对的地方在于证据，但他仍错。"
        )
        == "你说得对的地方在于证据，但他仍错。"
    )
    assert (
        BookFriendAgent._strip_sycophantic_opener("你说得对。")
        == "你说得对。"
    )


def test_has_citation_detects_quotes_and_chapters() -> None:
    assert BookFriendAgent._has_citation('原文说"是我对不住你们"。')
    assert BookFriendAgent._has_citation('他说"是我对不住你们"。')
    assert BookFriendAgent._has_citation("见第4章那段。")
    assert BookFriendAgent._has_citation(
        "原文：转眼之间，两人已拆了三百余招，钦服对方了得。"
    )
    assert not BookFriendAgent._has_citation("我觉得他挺复杂。")


def test_has_citation_ignores_meta_commentary() -> None:
    assert not BookFriendAgent._has_citation(
        '上一轮我没写引文——那句"证据摆在眼前却读不懂"是我的概括。'
    )
    assert not BookFriendAgent._has_citation(
        '上一轮我没写引文——那句"反复回到同几件旧物上打转"是我的概括。'
    )


class FakeQuoteClient:
    def __init__(self) -> None:
        self.calls: list[list[dict[str, Any]]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls.append(messages)
        if len(self.calls) == 1:
            return LLMResponse(
                content="",
                tool_calls=[
                    ToolCall(id="call1", name="list_chapters", arguments="{}")
                ],
                annotations=[],
                prompt_tokens=10,
                completion_tokens=5,
                finish_reason="tool_calls",
            )
        if len(self.calls) == 2:
            content = "原文说“这是根本不存在的长引文内容”。"
        else:
            content = "这段我记得，但本地原文里没有那句引文，先不作原文引用。"
        return LLMResponse(
            content=content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="stop",
        )


def make_temp_book(tmp_path: Path) -> Book:
    raw = tmp_path / "测试书" / "raw"
    raw.mkdir(parents=True)
    text = "他早已自恨当年太过心急躁怒，重罚了四名无辜的弟子。\n"
    (raw / "001_第一章.txt").write_text(text, encoding="utf-8")
    manifest = {
        "sections": [
            {
                "seq": 1,
                "kind": "chapter",
                "title": "第一章",
                "file": "001_第一章.txt",
                "chars": len(text),
            }
        ]
    }
    (raw / "manifest.json").write_text(
        json.dumps(manifest, ensure_ascii=False),
        encoding="utf-8",
    )
    return Book(tmp_path, "测试书")


class FakeZeroToolClient:
    def __init__(self) -> None:
        self.calls: list[list[dict[str, Any]]] = []

    def chat(
        self,
        messages: list[dict[str, Any]],
        **kwargs: Any,
    ) -> LLMResponse:
        self.calls.append(messages)
        if len(self.calls) == 1:
            content = '原文说"是我对不住你们"。'
        else:
            content = "他后来对陆乘风认过错，但原话我记不清。"
        return LLMResponse(
            content=content,
            tool_calls=[],
            annotations=[],
            prompt_tokens=10,
            completion_tokens=5,
            finish_reason="stop",
        )


def test_extract_quote_candidates_reads_unquoted_source_cue() -> None:
    assert BookFriendAgent.extract_quote_candidates(
        "原文：他早已自恨当年太过心急躁怒。"
    ) == ["他早已自恨当年太过心急躁怒"]


def test_unverified_quotes_can_mark_unquoted_source_text() -> None:
    agent = make_agent()

    assert agent._unverified_quotes(
        "原文：从来没有把弟子的死活放在心上。"
    ) == ["从来没有把弟子的死活放在心上"]


def test_finalize_marks_unverified_quotes() -> None:
    agent = make_agent()
    result = agent._finalize(
        "黄药师后悔过吗？",
        '原文说"从来没有把弟子的死活放在心上"。',
        "ok",
        time.monotonic(),
        Usage(),
        [],
        None,  # type: ignore[arg-type]
        False,
    )

    assert "这句我没在原文里核到" in result.answer
    assert any(
        event.get("event") == "quote_unverified" for event in result.trace
    )


def test_agent_retries_when_zero_tools_but_cites_text(tmp_path: Path) -> None:
    provider = ProviderConfig(
        name="fake",
        api_key="",
        base_url="http://127.0.0.1",
        timeout=1,
        max_retries=1,
        max_output_tokens=1024,
    )
    model = ModelSpec(alias="fake", provider="fake", model="fake")
    agent = BookFriendAgent(
        make_temp_book(tmp_path),
        provider,
        model,
        max_steps=5,
        max_tool_calls=1,
        time_budget_s=10,
    )
    client = FakeZeroToolClient()
    agent.client = client  # type: ignore[assignment]

    result = agent.run_question("黄药师对陆乘风怎么样？")

    assert result.status == "ok"
    assert result.usage["llm_calls"] == 2
    assert any(
        event.get("event") == "source_retry" for event in result.trace
    )
    assert "一次工具都没用" in client.calls[1][-1]["content"]
    assert "是我对不住你们" not in result.answer


def test_agent_retries_once_when_quote_is_not_in_corpus(tmp_path: Path) -> None:
    provider = ProviderConfig(
        name="fake",
        api_key="",
        base_url="http://127.0.0.1",
        timeout=1,
        max_retries=1,
        max_output_tokens=1024,
    )
    model = ModelSpec(alias="fake", provider="fake", model="fake")
    agent = BookFriendAgent(
        make_temp_book(tmp_path),
        provider,
        model,
        max_steps=5,
        max_tool_calls=3,
        time_budget_s=10,
    )
    client = FakeQuoteClient()
    agent.client = client  # type: ignore[assignment]

    result = agent.run_question("黄药师后悔过吗？")

    assert result.status == "ok"
    assert result.usage["llm_calls"] == 3
    assert any(
        event.get("event") == "quote_retry" for event in result.trace
    )
    assert "没有在本地原文中找到" in client.calls[2][-1]["content"]
    assert "根本不存在的长引文" not in result.answer

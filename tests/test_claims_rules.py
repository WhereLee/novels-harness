from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from bookfriend.claims import ClaimChecker
from bookfriend.usage import Usage


CHARACTERS = [
    {"name": "林默", "aliases": ["阿默"]},
    {"name": "沈舟", "aliases": []},
]


def make_checker(tmp_path: Path) -> ClaimChecker:
    memory_root = tmp_path / "memory"
    memory_root.mkdir(parents=True, exist_ok=True)
    (memory_root / "characters.json").write_text(
        json.dumps(CHARACTERS, ensure_ascii=False),
        encoding="utf-8",
    )
    return ClaimChecker(
        object(),  # type: ignore[arg-type]
        object(),  # type: ignore[arg-type]
        Usage(),
        memory_root=memory_root,
    )


def texts(claims: list[dict[str, Any]]) -> list[str]:
    return [str(claim["text"]) for claim in claims]


# ---------------------------------------------------------------------------
# extract_claims 的筛选规则
# ---------------------------------------------------------------------------


def test_extract_claims_drops_sentences_shorter_than_the_minimum(
    tmp_path: Path,
) -> None:
    checker = make_checker(tmp_path)

    assert checker.extract_claims("第3章，他杀了人。") == []


def test_extract_claims_drops_questions(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    assert checker.extract_claims("第3章里，林默是不是把密信交给了沈舟？") == []
    assert checker.extract_claims("第3章里，林默是不是把密信交给了沈舟?") == []


def test_extract_claims_drops_sentences_addressed_to_the_user(
    tmp_path: Path,
) -> None:
    checker = make_checker(tmp_path)

    assert checker.extract_claims("你觉得林默把密信烧了这件事怎么看。") == []


def test_extract_claims_needs_a_chapter_number_or_a_known_name(
    tmp_path: Path,
) -> None:
    checker = make_checker(tmp_path)

    assert checker.extract_claims("这一段里他亲手把密信烧了，写得非常克制。") == []


def test_extract_claims_keeps_a_sentence_with_only_a_known_name(
    tmp_path: Path,
) -> None:
    checker = make_checker(tmp_path)

    claims = checker.extract_claims("林默在铁枪庙里亲手把密信烧了。")

    assert len(claims) == 1
    assert claims[0]["chapter"] is None
    assert claims[0]["names"] == ["林默"]
    assert claims[0]["text"] == "林默在铁枪庙里亲手把密信烧了。"


def test_extract_claims_keeps_a_sentence_with_only_a_chapter_number(
    tmp_path: Path,
) -> None:
    checker = make_checker(tmp_path)

    claims = checker.extract_claims("第5章里，他独自一人在襄阳守城。")

    assert len(claims) == 1
    assert claims[0]["chapter"] == 5
    assert claims[0]["names"] == []


def test_extract_claims_requires_a_claim_keyword(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    assert checker.extract_claims("林默和沈舟两个人在铁枪庙里说了很多话。") == []


def test_extract_claims_carries_the_chapter_number_forward(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    claims = checker.extract_claims(
        "第3章里，林默把密信交给了沈舟。他随后独自一人在襄阳守城。"
    )

    assert len(claims) == 2
    assert {claim["chapter"] for claim in claims} == {3}


def test_extract_claims_ranks_by_score_and_honours_max_claims(
    tmp_path: Path,
) -> None:
    checker = make_checker(tmp_path)
    answer = "第3章里，林默把密信交给了沈舟。第5章里，他独自一人在襄阳守城。"

    ranked = checker.extract_claims(answer)

    assert ranked[0]["score"] > ranked[1]["score"]
    assert "沈舟" in ranked[0]["names"]
    assert checker.extract_claims(answer, max_claims=1) == ranked[:1]


def test_extract_claims_rewards_quoting_the_source_text(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    claims = checker.extract_claims(
        "第3章原文里，林默把密信烧了。第3章里，林默把密信烧了。"
    )

    assert "原文" in claims[0]["text"]
    assert claims[0]["score"] > claims[1]["score"]


def test_extract_claims_deduplicates_identical_sentences(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)
    sentence = "第3章里，林默把密信交给了沈舟。"

    claims = checker.extract_claims(sentence + sentence)

    assert texts(claims) == [sentence]


def test_extract_claims_normalizes_newlines_into_sentences(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    claims = checker.extract_claims("第3章里，林默把密信交给了沈舟。\n后面这句没有依据。")

    assert len(claims) == 1
    assert "\n" not in claims[0]["text"]


# ---------------------------------------------------------------------------
# _ngrams
# ---------------------------------------------------------------------------


def test_ngrams_cover_the_requested_sizes_without_duplicates() -> None:
    terms = ClaimChecker._ngrams("林默把密信")

    assert set(terms) == {"林默把密", "默把密信", "林默把密信"}
    assert len(terms) == len(set(terms))


def test_ngrams_honours_min_and_max_length() -> None:
    terms = ClaimChecker._ngrams("林默把密信", min_len=2, max_len=3)

    assert set(terms) == {
        "林默",
        "默把",
        "把密",
        "密信",
        "林默把",
        "默把密",
        "把密信",
    }


def test_ngrams_ignore_short_or_non_chinese_runs() -> None:
    assert ClaimChecker._ngrams("三个字") == []
    assert ClaimChecker._ngrams("hello world") == []
    assert ClaimChecker._ngrams("") == []


def test_ngrams_collapse_repeated_substrings() -> None:
    assert ClaimChecker._ngrams("甲甲甲甲甲甲") == ["甲甲甲甲", "甲甲甲甲甲", "甲甲甲甲甲甲"]


def test_ngrams_are_capped() -> None:
    distinct = "".join(chr(0x4E00 + index) for index in range(100))

    assert len(ClaimChecker._ngrams(distinct)) == 200


# ---------------------------------------------------------------------------
# _terms
# ---------------------------------------------------------------------------


def test_terms_collect_quotes_keywords_and_names(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    terms = checker._terms("林默说：“这封密信是我亲手烧的。”")

    assert terms[0] == "这封密信是我亲手烧的。"
    assert "密信" in terms
    assert "林默" in terms
    assert "遗书" not in terms
    assert len(terms) == len(set(terms))


def test_terms_only_pick_keywords_that_appear_in_the_text(
    tmp_path: Path,
) -> None:
    checker = make_checker(tmp_path)

    # 关键词表按字面匹配：只有“烧了”没有“烧的”，所以这句不会带出该关键词。
    assert "烧了" not in checker._terms("我亲手烧的")
    assert "烧了" in checker._terms("我亲手烧了它")


def test_terms_include_character_aliases(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    terms = checker._terms("阿默把那封密信藏了起来。")

    assert "阿默" in terms
    assert "密信" in terms


def test_terms_ignore_quotes_that_are_too_short(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    terms = checker._terms('他说"信"的时候很平静。')

    assert "信" not in terms


def test_terms_of_empty_text_are_empty(tmp_path: Path) -> None:
    checker = make_checker(tmp_path)

    assert checker._terms("") == []


# ---------------------------------------------------------------------------
# format_note
# ---------------------------------------------------------------------------


def test_format_note_only_reports_contradictions_with_a_correction() -> None:
    note = ClaimChecker.format_note(
        [
            {
                "claim": "信是林默写的",
                "status": "contradicted",
                "correction": "信是沈舟写的",
            }
        ]
    )

    assert note.startswith("\n\n（校正：")
    assert "信是沈舟写的" in note


def test_format_note_joins_several_corrections() -> None:
    note = ClaimChecker.format_note(
        [
            {"status": "contradicted", "correction": "第一条修正"},
            {"status": "contradicted", "correction": "第二条修正"},
        ]
    )

    assert "第一条修正" in note
    assert "第二条修正" in note
    assert "；" in note


def test_format_note_is_empty_without_usable_corrections() -> None:
    assert ClaimChecker.format_note([]) == ""
    assert (
        ClaimChecker.format_note([{"status": "contradicted", "correction": "  "}])
        == ""
    )
    assert (
        ClaimChecker.format_note(
            [{"status": "supported", "correction": "不该出现"}]
        )
        == ""
    )
    assert (
        ClaimChecker.format_note(
            [{"status": "unverified", "correction": "不该出现"}]
        )
        == ""
    )
    assert ClaimChecker.format_note([{"status": "contradicted"}]) == ""

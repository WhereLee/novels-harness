from __future__ import annotations

from bookfriend.factbench import FACT_CASES, score_answer


def case(case_id: str) -> dict:
    return next(item for item in FACT_CASES if item["id"] == case_id)


def test_factbench_ids_are_unique() -> None:
    ids = [item["id"] for item in FACT_CASES]
    assert len(ids) == len(set(ids))
    assert len(ids) >= 12


def test_factbench_scores_required_groups() -> None:
    assert score_answer(
        "是欧阳锋和杨康在铁枪庙揭开的。",
        case("five-monsters"),
    )["passed"]
    result = score_answer("是黄药师杀的。", case("five-monsters"))
    assert not result["passed"]
    assert result["missing"]


def test_factbench_scores_alternatives() -> None:
    assert score_answer(
        "洪七公教了他降龙十八掌，先传十五掌。",
        case("guojing-18"),
    )["passed"]
    assert not score_answer(
        "江南七怪教的。",
        case("guojing-18"),
    )["passed"]


def test_factbench_scores_multi_group_case() -> None:
    assert score_answer(
        "冯衡默写九阴真经，耗尽心血而死。",
        case("feng-heng-death"),
    )["passed"]
    assert not score_answer(
        "黄夫人病死了。",
        case("feng-heng-death"),
    )["passed"]

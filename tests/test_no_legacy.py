from __future__ import annotations

from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src"

# 基准/实验模块按设计绑定《射雕英雄传》，是唯一允许出现书名与人物的地方。
BENCHMARK = {
    "bookfriend": {"runner.py", "factbench.py", "dialogue.py", "challenges.py"},
    "novel_harness": {"runner.py", "cli.py"},
}

FORBIDDEN = [
    "射雕",
    "神雕",
    "黄药师",
    "郭靖",
    "周伯通",
    "黄蓉",
    "欧阳锋",
    "杨康",
    "金庸",
]


def _modules(package: str) -> list[Path]:
    return sorted((SRC / package).glob("*.py"))


def _runtime_modules(package: str) -> list[Path]:
    allowed = BENCHMARK[package]
    return [path for path in _modules(package) if path.name not in allowed]


def test_every_module_is_classified() -> None:
    """守卫必须覆盖 src 下每个模块，否则新文件会悄悄逃过检查。"""
    for package in BENCHMARK:
        names = {path.name for path in _modules(package)}
        unknown = names - BENCHMARK[package]
        assert unknown, f"{package} 没有待检查的运行时模块"
        assert names >= BENCHMARK[package], (
            f"{package} 的基准模块清单里有不存在的文件："
            f"{sorted(BENCHMARK[package] - names)}"
        )


def test_runtime_modules_have_no_legacy_book_terms() -> None:
    for package in BENCHMARK:
        for path in _runtime_modules(package):
            text = path.read_text(encoding="utf-8")
            for term in FORBIDDEN:
                assert term not in text, f"{package}/{path.name} still contains {term}"


def test_only_benchmark_modules_carry_book_terms() -> None:
    for package, allowed in BENCHMARK.items():
        for path in _modules(package):
            text = path.read_text(encoding="utf-8")
            hits = [term for term in FORBIDDEN if term in text]
            if path.name not in allowed:
                continue
            assert hits, (
                f"{package}/{path.name} 被列为基准模块但没有任何书名/人物，"
                "清单可能已经过时"
            )

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import DEFAULT_RUNS_ROOT, MODELS, get_model, get_provider_config, load_env
from .report import build_report
from .runner import DEFAULT_MODELS, Q1, Q2, run_experiment, run_one


def _force_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def _print_result(result: dict) -> None:
    print(f"run_id: {result.get('run_id')}")
    print(f"model: {result.get('model')} ({result.get('model_id')})")
    print(f"status: {result.get('status')}")
    for key, label in (("a1", "Q1"), ("a2", "Q2")):
        answer = result.get(key)
        if not answer:
            continue
        print(f"\n{label}: {result.get('q1') if key == 'a1' else result.get('q2')}")
        print(f"evidence: {answer.get('evidence_level') or '-'}")
        print(f"\n{answer.get('answer', '')}")
        citations = answer.get("citations") or []
        if citations:
            print("\n引用：")
            for citation in citations:
                print(
                    f"- 第{citation.get('chapter')}章 "
                    f"{citation.get('lines')}：{citation.get('quote')}"
                )
    usage = result.get("usage") or {}
    print(
        f"\nusage: {usage.get('prompt_tokens')}+{usage.get('completion_tokens')} tokens, "
        f"{usage.get('tool_calls')} tool calls, {usage.get('elapsed_ms')} ms"
    )
    print(f"dir: {DEFAULT_RUNS_ROOT / str(result.get('run_id'))}")


def cmd_models(args: argparse.Namespace) -> int:
    load_env()
    for alias, spec in MODELS.items():
        provider = get_provider_config(spec.provider)
        print(
            f"{alias:16} provider={spec.provider:9} model={spec.model:20} "
            f"base={provider.base_url} key={'set' if provider.api_key else 'missing'}"
        )
    return 0


def cmd_smoke(args: argparse.Namespace) -> int:
    result = run_one(args.model, 0, q1=args.question, q2=None)
    _print_result(result)
    return 0 if result.get("status") == "ok" else 1


def cmd_run(args: argparse.Namespace) -> int:
    models = [item.strip() for item in args.models.split(",") if item.strip()]
    summary = run_experiment(
        models=models,
        runs_per_model=args.runs,
        q1=args.q1,
        q2=args.q2,
    )
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


def cmd_list(args: argparse.Namespace) -> int:
    root = Path(args.runs_root)
    if not root.is_dir():
        print("还没有 runs/")
        return 0
    for result_path in sorted(root.glob("*/result.json")):
        try:
            result = json.loads(result_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        usage = result.get("usage") or {}
        print(
            f"{result.get('run_id')}  {result.get('model')}  "
            f"{result.get('status')}  "
            f"{usage.get('prompt_tokens')}+{usage.get('completion_tokens')}"
        )
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    path = Path(args.runs_root) / args.run_id / "result.json"
    if not path.is_file():
        print(f"找不到 {path}", file=sys.stderr)
        return 2
    result = json.loads(path.read_text(encoding="utf-8"))
    _print_result(result)
    return 0


def cmd_report(args: argparse.Namespace) -> int:
    runs_root = Path(args.runs_root)
    output = Path(args.output) if args.output else runs_root / "REPORT.md"
    path = build_report(
        runs_root / "summary.json",
        runs_root,
        output,
    )
    print(path)
    return 0


def cmd_web(args: argparse.Namespace) -> int:
    """Only run the web-search phase, for connectivity debugging."""
    from .book import Book
    from .config import get_data_root
    from .harness import Harness
    from .runner import _run_id

    load_env()
    model = get_model(args.model)
    provider = get_provider_config(model.provider)
    if not provider.api_key:
        print(f"{args.model} 缺少 key", file=sys.stderr)
        return 2
    book = Book(get_data_root(), "射雕英雄传")
    run_id = _run_id(args.model, 99)
    harness = Harness(
        book,
        model,
        provider,
        DEFAULT_RUNS_ROOT / run_id,
        run_id,
    )
    try:
        web = harness._web_phase(args.question)
        print(json.dumps(web, ensure_ascii=False, indent=2))
        print(f"\ndir: {DEFAULT_RUNS_ROOT / run_id}")
        return 0
    finally:
        harness.logger.close()


def main(argv: list[str] | None = None) -> int:
    _force_utf8()
    parser = argparse.ArgumentParser(
        prog="novel-harness",
        description="Evidence-grounded novel QA harness for model comparison.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_models = sub.add_parser("models", help="列出模型和 key 状态")
    p_models.set_defaults(func=cmd_models)

    p_smoke = sub.add_parser("smoke", help="单模型单问题冒烟测试")
    p_smoke.add_argument("--model", default="mimo-flash")
    p_smoke.add_argument("--question", default=Q1)
    p_smoke.set_defaults(func=cmd_smoke)

    p_run = sub.add_parser("run", help="跑完整实验")
    p_run.add_argument(
        "--models", default=",".join(DEFAULT_MODELS), help="逗号分隔的模型别名"
    )
    p_run.add_argument("--runs", type=int, default=2)
    p_run.add_argument("--q1", default=Q1)
    p_run.add_argument("--q2", default=Q2)
    p_run.set_defaults(func=cmd_run)

    p_list = sub.add_parser("list", help="列出已完成的 runs")
    p_list.add_argument("--runs-root", default=str(DEFAULT_RUNS_ROOT))
    p_list.set_defaults(func=cmd_list)

    p_show = sub.add_parser("show", help="显示某次 run 的结果")
    p_show.add_argument("run_id")
    p_show.add_argument("--runs-root", default=str(DEFAULT_RUNS_ROOT))
    p_show.set_defaults(func=cmd_show)

    p_report = sub.add_parser("report", help="把 summary.json 汇总成 Markdown")
    p_report.add_argument("--runs-root", default=str(DEFAULT_RUNS_ROOT))
    p_report.add_argument("--output", default="")
    p_report.set_defaults(func=cmd_report)

    p_web = sub.add_parser("web", help="只跑联网搜索阶段，调试用")
    p_web.add_argument("--model", default="mimo-flash")
    p_web.add_argument("--question", default=Q1)
    p_web.set_defaults(func=cmd_web)

    args = parser.parse_args(argv)
    return args.func(args)

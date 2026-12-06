from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

from .challenges import CHALLENGES, run_all_challenges, run_challenge
from .chat import run_chat
from .dialogue import DIALOGUES, run_all_dialogues, run_dialogue
from .factbench import FACT_CASES, run_factbench
from .runner import PAIR, RUNS_ROOT, SINGLES, run_all, run_single
from .webtest import run_all_web_tests


def _force_utf8() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")


def cmd_tasks(args: argparse.Namespace) -> int:
    print("PAIR:")
    for index, question in enumerate(PAIR, 1):
        print(f"  Q{index}: {question}")
    print("SINGLES:")
    for index, question in enumerate(SINGLES, 1):
        print(f"  {index}: {question}")
    return 0


def cmd_smoke(args: argparse.Namespace) -> int:
    result = run_single(
        args.question,
        task_id="smoke",
        run_dir=RUNS_ROOT / "smoke",
        alias=args.model,
    )
    print(f"status: {result.status}")
    print(f"elapsed: {result.elapsed_ms / 1000:.1f}s")
    print(f"usage: {json.dumps(result.usage, ensure_ascii=False)}")
    print(f"tools: {[item['tool'] for item in result.tool_trace]}")
    print("\n" + result.answer)
    return 0 if result.status == "ok" else 1


def cmd_run(args: argparse.Namespace) -> int:
    run_dir = run_all(alias=args.model)
    print(f"\nrun_dir: {run_dir}")
    return 0


def cmd_dialogues(args: argparse.Namespace) -> int:
    run_dir = run_all_dialogues(alias=args.model)
    print(f"\nrun_dir: {run_dir}")
    return 0


def cmd_dialogue(args: argparse.Namespace) -> int:
    dialogue = next(
        (item for item in DIALOGUES if item["id"] == args.id),
        None,
    )
    if dialogue is None:
        print(f"未知 dialogue id：{args.id}", file=sys.stderr)
        return 2
    run_dir = RUNS_ROOT / "dialogues" / datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    run_dialogue(dialogue, run_dir=run_dir, alias=args.model)
    print(f"\nrun_dir: {run_dir}")
    return 0


def cmd_webtests(args: argparse.Namespace) -> int:
    run_dir = run_all_web_tests(alias=args.model)
    print(f"\nrun_dir: {run_dir}")
    return 0


def cmd_challenges(args: argparse.Namespace) -> int:
    run_dir = run_all_challenges(
        alias=args.model,
        verify=args.verify,
        claim_check=args.claim_check,
    )
    print(f"\nrun_dir: {run_dir}")
    return 0


def cmd_challenge(args: argparse.Namespace) -> int:
    challenge = next(
        (item for item in CHALLENGES if item["id"] == args.id),
        None,
    )
    if challenge is None:
        print(f"未知 challenge id：{args.id}", file=sys.stderr)
        return 2
    run_dir = RUNS_ROOT / "challenges" / datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir.mkdir(parents=True, exist_ok=True)
    run_challenge(
        challenge,
        run_dir=run_dir,
        alias=args.model,
        verify=args.verify,
        claim_check=args.claim_check,
    )
    print(f"\nrun_dir: {run_dir}")
    return 0


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    uvicorn.run(
        "bookfriend.server:app",
        host=args.host,
        port=args.port,
        reload=args.reload,
    )
    return 0


def cmd_factbench(args: argparse.Namespace) -> int:
    cases = None
    if args.case:
        selected = set(args.case)
        cases = [
            case
            for case in FACT_CASES
            if case["id"] in selected
        ]
        if not cases:
            print(f"未知 factbench id：{', '.join(args.case)}", file=sys.stderr)
            return 2
    run_dir = run_factbench(
        alias=args.model,
        max_tool_calls=args.max_tool_calls,
        verify=args.verify,
        claim_check=args.claim_check,
        cases=cases,
    )
    print(f"\nrun_dir: {run_dir}")
    return 0


def cmd_chat(args: argparse.Namespace) -> int:
    if args.session:
        session_path = Path(args.session)
    else:
        session_path = (
            RUNS_ROOT
            / "chat"
            / f"{datetime.now().strftime('%Y%m%d-%H%M%S')}.jsonl"
        )
    run_chat(
        session_path=session_path,
        model=args.model,
        verify=args.verify,
        claim_check=args.claim_check,
    )
    print(f"\nsession: {session_path}")
    return 0


def cmd_show(args: argparse.Namespace) -> int:
    run_dir = Path(args.run_dir)
    summary = run_dir / "summary.json"
    if not summary.is_file():
        print(f"找不到 {summary}", file=sys.stderr)
        return 2
    data = json.loads(summary.read_text(encoding="utf-8"))
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0


def main(argv: list[str] | None = None) -> int:
    _force_utf8()
    parser = argparse.ArgumentParser(prog="bookfriend")
    sub = parser.add_subparsers(dest="command", required=True)

    p_tasks = sub.add_parser("tasks")
    p_tasks.set_defaults(func=cmd_tasks)

    p_serve = sub.add_parser("serve")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8000)
    p_serve.add_argument("--reload", action="store_true")
    p_serve.set_defaults(func=cmd_serve)

    p_smoke = sub.add_parser("smoke")
    p_smoke.add_argument("--model", default="mimo-flash")
    p_smoke.add_argument("--question", default=SINGLES[0])
    p_smoke.set_defaults(func=cmd_smoke)

    p_run = sub.add_parser("run")
    p_run.add_argument("--model", default="mimo-flash")
    p_run.set_defaults(func=cmd_run)

    p_dialogues = sub.add_parser("dialogues")
    p_dialogues.add_argument("--model", default="mimo-flash")
    p_dialogues.set_defaults(func=cmd_dialogues)

    p_dialogue = sub.add_parser("dialogue")
    p_dialogue.add_argument("--id", required=True)
    p_dialogue.add_argument("--model", default="mimo-flash")
    p_dialogue.set_defaults(func=cmd_dialogue)

    p_webtests = sub.add_parser("webtests")
    p_webtests.add_argument("--model", default="mimo-flash")
    p_webtests.set_defaults(func=cmd_webtests)

    p_challenges = sub.add_parser("challenges")
    p_challenges.add_argument("--model", default="mimo-flash")
    p_challenges.add_argument("--verify", action="store_true")
    p_challenges.add_argument("--claim-check", action="store_true")
    p_challenges.set_defaults(func=cmd_challenges)

    p_challenge = sub.add_parser("challenge")
    p_challenge.add_argument("--id", required=True)
    p_challenge.add_argument("--model", default="mimo-flash")
    p_challenge.add_argument("--verify", action="store_true")
    p_challenge.add_argument("--claim-check", action="store_true")
    p_challenge.set_defaults(func=cmd_challenge)

    p_factbench = sub.add_parser("factbench")
    p_factbench.add_argument("--model", default="mimo-flash")
    p_factbench.add_argument("--max-tool-calls", type=int, default=8)
    p_factbench.add_argument("--verify", action="store_true")
    p_factbench.add_argument("--claim-check", action="store_true")
    p_factbench.add_argument(
        "--case",
        action="append",
        default=[],
        help="只跑指定 id，可重复",
    )
    p_factbench.set_defaults(func=cmd_factbench)

    p_chat = sub.add_parser("chat")
    p_chat.add_argument("--session", default="")
    p_chat.add_argument("--model", default="mimo-flash")
    p_chat.add_argument("--verify", action="store_true")
    p_chat.add_argument("--claim-check", action="store_true")
    p_chat.set_defaults(func=cmd_chat)

    p_show = sub.add_parser("show")
    p_show.add_argument("run_dir")
    p_show.set_defaults(func=cmd_show)

    args = parser.parse_args(argv)
    return args.func(args)

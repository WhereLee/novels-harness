#!/usr/bin/env python
"""输出 bookfriend 依赖图审计结果；存在基线外违规时退出码 1。"""

from __future__ import annotations

import json
from pathlib import Path

from bookfriend.architecture import scan, summarize


def main() -> int:
    root = Path(__file__).resolve().parents[1] / "src"
    report = summarize(scan(root))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 1 if report["new_violations"] else 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Shared provenance for V1-10b evidence artifacts.

``dirty`` reflects the whole worktree; ``dirtyCode`` ignores evidence/docs so a
previous artifact write does not taint later runs. Round C can diff
``commit..HEAD`` for the code paths to verify the binding.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE_PATHS = ("src", "scripts", "tests", "web-next/src", "pyproject.toml")


def provenance() -> dict:
    try:
        commit = subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=ROOT, text=True
        ).strip()
        code_commit = subprocess.check_output(
            ["git", "log", "-1", "--format=%H", "--", *CODE_PATHS],
            cwd=ROOT,
            text=True,
        ).strip()
        dirty = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain"], cwd=ROOT, text=True
            ).strip()
        )
        dirty_code = bool(
            subprocess.check_output(
                ["git", "status", "--porcelain", "--", *CODE_PATHS],
                cwd=ROOT,
                text=True,
            ).strip()
        )
    except (OSError, subprocess.CalledProcessError):
        commit, code_commit, dirty, dirty_code = "", "", None, None
    return {
        "commit": commit,
        "codeCommit": code_commit,
        "dirty": dirty,
        "dirtyCode": dirty_code,
        "codePaths": list(CODE_PATHS),
        "command": "python scripts/"
        + Path(sys.argv[0]).name
        + "".join(f" {arg}" for arg in sys.argv[1:]),
    }

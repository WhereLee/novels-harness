#!/usr/bin/env python
"""Anchors gate (G0-A) + completion-statement generator (G0-E).

Default mode checks (all must pass):
  1. Markdown table rows whose first cell matches ^(F|V|E)\\d{2}[a-d]?$.
     - Column count by prefix: F=6, V=5, E=4; every cell non-empty.
     - F/V "现状" split on [·/、]: each token in the allowed set.
     - F/V "目标证据" fullmatch E[123].
     - "阶段" cell (F col 6, V col 5, E col 3) must contain a milestone token
       (G0/G1/G2/G3/H1/H2/H3/H4/H5/L1) or one of 回归/全程.
     - E "证据" non-empty.
  2. Actual ID list == hardcoded expected set (F 26, V 16, E 15, total 57).
     Missing / duplicate / unknown IDs all fail.
  3. Frozen doc hash: SHA-256 from DECISIONS.md V2-D05 block must equal
     sha256(git cat-file blob HEAD:docs/ARCHITECTURE_foundation.md) (LF/committed
     content), compared in full.

--statement mode (P6 completion-statement generation; G0-E):
  - Before any statement can be emitted, the full manifest-integrity checks of
    the default gate run first: parse_anchors (column/status/evidence rules),
    check_sets (exact 57-ID set; missing / duplicate / unknown all fail),
    check_stages, and the frozen-doc hash comparison (DECISIONS V2-D05 vs
    git HEAD blob of docs/ARCHITECTURE_foundation.md). Any inconsistency ->
    STATEMENT FAIL, exit 1, and no STATUS line is printed (G0-K hardening;
    deleting, renaming or injecting rows can no longer yield CLOSED).
  - Once the manifest is consistent, selects all F/V anchors by default, or
    only --ids (comma separated, subset semantics preserved).
  - E-prefixed IDs (no 现状 column) or unknown IDs fail with exit 1.
  - A row is closed iff every token of its 现状 cell (split on [·/、]) is
    "已闭合"; anything else is open.
  - Prints generation date, selected/closed/open counts, STATUS: CLOSED or
    STATUS: NOT CLOSED, and the open-ID list. Exit 0 only when every selected
    row is closed, else 1.

Usage:
  python scripts/anchors_gate.py [--anchors P] [--decisions P] [--root D]
  python scripts/anchors_gate.py --statement [--ids F05a,F09] [--anchors P] [--root D]
Exit 0 on GATE PASS (default) or STATUS: CLOSED (statement), 1 on any failure.
Stdlib only.
"""
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ID_RE = re.compile(r"^(F|V|E)\d{2}[a-d]?$")
COLS = {"F": 6, "V": 5, "E": 4}
STATUS_ALLOWED = {"缺失", "部分", "偏离", "已实现待回归", "已闭合"}
STATUS_SPLIT_RE = re.compile(r"[·/、]")
EVIDENCE_RE = re.compile(r"E[123]")
SHA256_RE = re.compile(r"\b[0-9a-f]{64}\b")
ADR_SECTION_RE = re.compile(r"^##\s+V2-D05\b")
STAGE_COL = {"F": 5, "V": 4, "E": 2}  # 0-based: F col6, V col5, E col3
STAGE_RE = re.compile(r"(?<![0-9A-Za-z])(?:G[0-3]|H[1-5]|L1)(?![0-9])")
STAGE_WORDS = ("回归", "全程")

F_EXPECTED = [
    "F01", "F02", "F03", "F04", "F05a", "F05b", "F06", "F07", "F08", "F09",
    "F10a", "F10b", "F11", "F12", "F13", "F14", "F15", "F16", "F17", "F18",
    "F19", "F20", "F21a", "F21b", "F21c", "F21d",
]
V_EXPECTED = [f"V{i:02d}" for i in range(1, 17)]
E_EXPECTED = [f"E{i:02d}" for i in range(1, 16)]
EXPECTED = F_EXPECTED + V_EXPECTED + E_EXPECTED


def split_row(line: str) -> list[str]:
    s = line.strip()
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [c.strip() for c in s.split("|")]


def parse_anchors(path: Path, errors: list[str]) -> tuple[dict[str, list[str]], dict[str, int]]:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        errors.append(f"锚点文档不可读: {path}: {exc}")
        return {}, {}
    rows: dict[str, list[str]] = {}
    linenos: dict[str, int] = {}
    for lineno, line in enumerate(text.splitlines(), 1):
        if not line.lstrip().startswith("|"):
            continue
        cells = split_row(line)
        if not cells or not ID_RE.match(cells[0]):
            continue
        anchor_id = cells[0]
        prefix = anchor_id[0]
        where = f"{path.name}:{lineno} {anchor_id}"
        if anchor_id in rows:
            errors.append(f"重复 ID: {where}")
            continue
        rows[anchor_id] = cells
        linenos[anchor_id] = lineno
        expected_cols = COLS[prefix]
        if len(cells) != expected_cols:
            errors.append(
                f"列数不符: {where} 实际 {len(cells)} 列, 期望 {expected_cols} 列"
            )
            continue
        empty = [i + 1 for i, c in enumerate(cells) if not c]
        if empty:
            errors.append(f"空单元格: {where} 列 {empty}")
            continue
        if prefix in ("F", "V"):
            status_idx = 3 if prefix == "F" else 2
            tokens = [t.strip() for t in STATUS_SPLIT_RE.split(cells[status_idx])]
            tokens = [t for t in tokens if t]
            if not tokens:
                errors.append(f"现状为空: {where}")
            for tok in tokens:
                if tok not in STATUS_ALLOWED:
                    errors.append(f"非法现状词: {where} 「{tok}」")
            ev = cells[status_idx + 1]
            if not EVIDENCE_RE.fullmatch(ev):
                errors.append(f"非法目标证据: {where} 「{ev}」 (需 E1/E2/E3)")
        else:  # E row: ID/要求/阶段/证据, non-empty already verified
            if not cells[2]:
                errors.append(f"E 行阶段为空: {where}")
            if not cells[3]:
                errors.append(f"E 行证据为空: {where}")
    return rows, linenos


def check_stages(
    rows: dict[str, list[str]], linenos: dict[str, int], errors: list[str]
) -> None:
    """G0-E: every F/V/E 阶段 cell must carry a milestone token or 回归/全程."""
    for anchor_id, cells in rows.items():
        idx = STAGE_COL[anchor_id[0]]
        if idx >= len(cells):  # column-count mismatch already reported
            continue
        cell = cells[idx]
        if not cell:  # empty cell already reported by parse_anchors
            continue
        if STAGE_RE.search(cell) or any(w in cell for w in STAGE_WORDS):
            continue
        lineno = linenos.get(anchor_id, 0)
        errors.append(
            f"非法阶段: {anchor_id} (行 {lineno}) 阶段「{cell}」"
            " (需含 G0/G1/G2/G3/H1/H2/H3/H4/H5/L1 之一, 或为 回归/全程)"
        )


def check_sets(rows: dict[str, list[str]], errors: list[str]) -> None:
    actual = list(rows)
    seen: list[str] = []
    for anchor_id in actual:
        if anchor_id not in EXPECTED:
            errors.append(f"未知 ID: {anchor_id}")
        else:
            seen.append(anchor_id)
    missing = [i for i in EXPECTED if i not in seen]
    if missing:
        errors.append(f"缺失 ID ({len(missing)}): {', '.join(missing)}")
    dupes = sorted({i for i in actual if actual.count(i) > 1})
    if dupes:  # unreachable given dict keying, kept as belt-and-braces
        errors.append(f"重复 ID: {', '.join(dupes)}")
    if len(rows) != len(EXPECTED):
        errors.append(f"锚点总数不符: 实际 {len(rows)}, 期望 {len(EXPECTED)}")


def status_cell(cells: list[str], prefix: str) -> str:
    return cells[3] if prefix == "F" else cells[2]


def is_closed(status: str) -> bool:
    tokens = [t.strip() for t in STATUS_SPLIT_RE.split(status)]
    tokens = [t for t in tokens if t]
    return bool(tokens) and all(t == "已闭合" for t in tokens)


def resolve_statement_ids(
    rows: dict[str, list[str]], raw: str | None, errors: list[str]
) -> list[str]:
    if raw is None:  # default: every F/V anchor in manifest order
        return [i for i in rows if i[0] in ("F", "V")]
    wanted = [s.strip() for s in raw.split(",")]
    wanted = [s for s in wanted if s]
    if not wanted:
        errors.append("--ids 未选择任何锚点")
        return []
    selected: list[str] = []
    seen: set[str] = set()
    for anchor_id in wanted:
        if not ID_RE.match(anchor_id):
            errors.append(f"未知 ID: 「{anchor_id}」 (需形如 F05a/V16)")
            continue
        if anchor_id.startswith("E"):
            errors.append(f"E 行无现状列, 不参与闭合判定: {anchor_id}")
            continue
        if anchor_id not in EXPECTED:
            errors.append(f"未知 ID: {anchor_id} (不在 F/V 锚点集合内)")
            continue
        if anchor_id not in rows:
            errors.append(f"ID 不在锚点清单中: {anchor_id} (清单缺失该行)")
            continue
        if anchor_id not in seen:
            seen.add(anchor_id)
            selected.append(anchor_id)
    order = {anchor_id: n for n, anchor_id in enumerate(rows)}
    return sorted(selected, key=order.__getitem__)


def run_statement(rows: dict[str, list[str]], ids: list[str], source: str) -> int:
    closed = 0
    open_items: list[tuple[str, str]] = []
    for anchor_id in ids:
        status = status_cell(rows[anchor_id], anchor_id[0])
        if is_closed(status):
            closed += 1
        else:
            open_items.append((anchor_id, status))
    print("完成声明 (由锚点清单生成)")
    print(f"生成日期: {date.today().isoformat()}")
    print(f"锚点来源: {source}")
    print(f"selected: {len(ids)}")
    print(f"closed: {closed}")
    print(f"open: {len(open_items)}")
    if open_items:
        print(f"未闭合 ID ({len(open_items)}): " + ", ".join(i for i, _ in open_items))
        print("未闭合明细: " + "; ".join(f"{i}={s}" for i, s in open_items))
        print("STATUS: NOT CLOSED")
        return 1
    print("STATUS: CLOSED")
    return 0


def parse_frozen_hash(decisions: Path, errors: list[str]) -> str | None:
    try:
        lines = decisions.read_text(encoding="utf-8").splitlines()
    except OSError as exc:
        errors.append(f"DECISIONS 不可读: {decisions}: {exc}")
        return None
    block: list[str] = []
    in_block = False
    for line in lines:
        if ADR_SECTION_RE.match(line):
            in_block = True
            continue
        if in_block and line.startswith("## "):
            break
        if in_block:
            block.append(line)
    if not block:
        errors.append("DECISIONS 中未找到 V2-D05 区块")
        return None
    found = sorted({m.group(0) for m in SHA256_RE.finditer("\n".join(block))})
    if not found:
        errors.append("V2-D05 区块中未找到 64 位小写 SHA-256")
        return None
    if len(found) > 1:
        errors.append(f"V2-D05 区块含多个 SHA-256, 无法唯一确定: {found}")
        return None
    return found[0]


def compute_blob_hash(root: Path, rel_path: str, errors: list[str]) -> str | None:
    ref = f"HEAD:{rel_path}"
    try:
        proc = subprocess.run(
            ["git", "cat-file", "blob", ref],
            cwd=str(root),
            capture_output=True,
            check=False,
        )
    except OSError as exc:
        errors.append(f"git 不可用: {exc}")
        return None
    if proc.returncode != 0:
        stderr = proc.stderr.decode("utf-8", "replace").strip()
        errors.append(f"git cat-file 失败 ({ref}): rc={proc.returncode} {stderr}")
        return None
    return hashlib.sha256(proc.stdout).hexdigest()


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:  # keep Chinese diagnostics readable in Git Bash / CI
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, OSError):
            pass
    here = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="btxt V2 anchors + frozen-hash gate")
    parser.add_argument("--root", default=str(here.parent), help="repo root")
    parser.add_argument(
        "--anchors",
        default=None,
        help="anchor doc (default <root>/docs/CONFORMANCE_ANCHORS_20261213.md)",
    )
    parser.add_argument(
        "--decisions",
        default=None,
        help="ADR doc (default <root>/docs/DECISIONS.md)",
    )
    parser.add_argument(
        "--statement",
        action="store_true",
        help="generate completion statement from anchor rows (P6); exit 0 only if all selected closed",
    )
    parser.add_argument(
        "--ids",
        default=None,
        help="comma-separated F/V IDs for --statement (default: all F/V anchors)",
    )
    args = parser.parse_args(argv)
    if args.ids is not None and not args.statement:
        parser.error("--ids 只能与 --statement 一起使用")

    root = Path(args.root).resolve()
    anchors = Path(args.anchors).resolve() if args.anchors else root / "docs" / "CONFORMANCE_ANCHORS_20261213.md"
    decisions = Path(args.decisions).resolve() if args.decisions else root / "docs" / "DECISIONS.md"
    frozen = root / "docs" / "ARCHITECTURE_foundation.md"
    try:
        rel_frozen = frozen.relative_to(root).as_posix()
    except ValueError:
        rel_frozen = None

    if args.statement:
        try:
            source = anchors.relative_to(root).as_posix()
        except ValueError:
            source = str(anchors)
        errors: list[str] = []
        if rel_frozen is None:
            errors.append(f"冻结文档不在仓库根内: {frozen}")
        # G0-K: statement 前强制执行与默认 gate 相同的清单完整性校验，
        # 任何不自洽（缺行/改名/注入/阶段非法/冻结哈希不符）都不得产出声明。
        rows, linenos = parse_anchors(anchors, errors)
        check_sets(rows, errors)
        check_stages(rows, linenos, errors)
        recorded = parse_frozen_hash(decisions, errors)
        computed = compute_blob_hash(root, rel_frozen, errors) if rel_frozen else None
        if recorded and computed and recorded != computed:
            errors.append(
                f"冻结哈希不一致: 记录 {recorded} != 计算 {computed} (blob HEAD:{rel_frozen})"
            )
        ids = resolve_statement_ids(rows, args.ids, errors) if not errors else []
        if errors:
            for err in errors:
                print(f"FAIL: {err}", file=sys.stderr)
            print(f"STATEMENT FAIL ({len(errors)} errors)", file=sys.stderr)
            return 1
        return run_statement(rows, ids, source)

    if rel_frozen is None:
        errors_pre = [f"冻结文档不在仓库根内: {frozen}"]
        print("\n".join(f"FAIL: {e}" for e in errors_pre), file=sys.stderr)
        return 1

    errors = []
    rows, linenos = parse_anchors(anchors, errors)
    check_sets(rows, errors)
    check_stages(rows, linenos, errors)

    recorded = parse_frozen_hash(decisions, errors)
    computed = compute_blob_hash(root, rel_frozen, errors)
    if recorded and computed and recorded != computed:
        errors.append(
            f"冻结哈希不一致: 记录 {recorded} != 计算 {computed} (blob HEAD:{rel_frozen})"
        )

    if errors:
        for err in errors:
            print(f"FAIL: {err}", file=sys.stderr)
        print(f"GATE FAIL ({len(errors)} errors)", file=sys.stderr)
        return 1

    f_count = sum(1 for i in rows if i.startswith("F"))
    v_count = sum(1 for i in rows if i.startswith("V"))
    e_count = sum(1 for i in rows if i.startswith("E"))
    print(f"F anchors: {f_count}")
    print(f"V anchors: {v_count}")
    print(f"E anchors: {e_count}")
    print(f"total: {len(rows)} (expected {len(EXPECTED)})")
    print(f"frozen sha256 (HEAD:{rel_frozen}): {computed[:16]}")
    print("GATE PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python
"""E14 资源预算校验（G0-B）。

数据源：docs/RESOURCE_BUDGET_20261213.md 中的两个 fenced csv 块
（service,limit_mib 与 item,size_gib），以及 platform/docker-compose.yml
的 mem_limit 与 Kafka 堆配置。

G0-M：同时校验 platform/docker-compose.prod.yml（若存在）——overlay 只允许
环境变量/profile 语义，出现任何资源声明键即失败并给出行号；文件缺失仅警告。
G0-O：overlay 检查优先用 PyYAML（yaml.compose）做结构化递归扫描，覆盖任意
层级的禁用键与 ``<<`` 合并键并给出路径/行号；PyYAML 不可用时回退行扫描
（覆盖引号键与冒号前空格，但锚点/合并键可能漏检并打印警告）。
base compose 仍为行解析（预算口径不变）。

成功打印 BUDGET PASS 与关键合计并退出 0；失败打印全部原因并退出 1。
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

try:  # G0-O：结构化 overlay 校验依赖 PyYAML；缺失时回退行扫描。
    import yaml
except ImportError:  # pragma: no cover - 由 CI 固定安装 pyyaml==6.0.3
    yaml = None

# 计划 §5 决策 6 的硬编码期望（MiB）。文档与 compose 都必须与之一致。
# V2-D10：mysql 768（默认 buffer pool 128M，RSS 约 400-500MB）；kafka 降为
# profile mq（默认不启动）但保留 1152 预算位，按 planned 规则校验。
EXPECTED_LIMITS_MIB: dict[str, int] = {
    "mysql": 768,
    "redis": 192,
    "kafka": 1152,
    "core": 896,
    "gateway": 640,
    "python": 768,
    "rabbit": 256,
    "prom": 320,
    "grafana": 192,
    "jaeger": 320,
    "node-exp": 64,
}
TOTAL_LIMIT_MIB = 5568
TOTAL_LIMIT_CEILING_MIB = 6144

RESIDENT_ITEMS = frozenset(
    {"images", "kafka_retention", "trace", "jsonl", "uploads", "backup_resident"}
)
EXTRA_ITEMS = frozenset({"slack", "weekly_temp"})
RESIDENT_SUM_GIB = 9.0
SLACK_GIB = 7.0
RESIDENT_PLUS_SLACK_GIB = 16.0
WEEKLY_TEMP_GIB = 1.0
TOLERANCE = 0.01

# compose 现状：4 个默认启动服务必须匹配；kafka（profile mq）与其余 planned 一样
# "出现即校验、缺失仅警告"，但一旦在 compose 中出现，就必须带 mem_limit 且等于
# 预算期望（G0-K：不得跳过）。
COMPOSE_PRESENT_EXPECTED: dict[str, int] = {
    "mysql": 768,
    "redis": 192,
    "commerce-core": 896,
    "quota-gateway": 640,
}
COMPOSE_PLANNED_EXPECTED: dict[str, int] = {
    "kafka": EXPECTED_LIMITS_MIB["kafka"],
    "python-ai": EXPECTED_LIMITS_MIB["python"],
    "rabbitmq": EXPECTED_LIMITS_MIB["rabbit"],
    "prometheus": EXPECTED_LIMITS_MIB["prom"],
    "grafana": EXPECTED_LIMITS_MIB["grafana"],
    "jaeger": EXPECTED_LIMITS_MIB["jaeger"],
    "node-exporter": EXPECTED_LIMITS_MIB["node-exp"],
}
# services 下只允许这 11 个；任何其他服务名（例如注入的 evil）直接失败。
COMPOSE_ALLOWED = frozenset(COMPOSE_PRESENT_EXPECTED) | frozenset(
    COMPOSE_PLANNED_EXPECTED
)
COMPOSE_PLANNED = tuple(COMPOSE_PLANNED_EXPECTED)
KAFKA_HEAP_MARKER = "-Xmx512m"
XMX_TOKEN_RE = re.compile(r"-Xmx\S*")
# deploy/limits 等资源声明未纳入预算模型，出现即失败（G0-K）。
FORBIDDEN_RESOURCE_KEY_RE = re.compile(
    r"^(deploy|limits|resources|mem_reservation|memswap_limit|cpus):(?:\s|$)"
)
# Overlay（docker-compose.prod.yml）只承载 profile/env 语义（G0-M）：
# 任何资源声明键（含 mem_limit 本身）都不允许出现在 overlay，否则绕过 base 预算校验。
OVERLAY_FORBIDDEN_KEYS = frozenset(
    {"mem_limit", "deploy", "limits", "resources", "mem_reservation",
     "memswap_limit", "cpus"}
)
# G0-O：YAML 合并键（<<: *anchor）会把锚点内容合并进 map，同样视为绕过手段。
OVERLAY_MERGE_KEY = "<<"
# 回退行扫描（PyYAML 不可用时）：覆盖引号键与冒号前空格，如 "mem_limit": 2000m。
OVERLAY_FALLBACK_KEY_RE = re.compile(
    r"""^["']?(mem_limit|deploy|limits|resources|mem_reservation|memswap_limit|cpus)["']?\s*:"""
)
OVERLAY_FALLBACK_MERGE_RE = re.compile(r"""^["']?<<["']?\s*:""")

CSV_BLOCK_RE = re.compile(
    r"^```csv[ \t]*\r?\n(.*?)^```[ \t]*$", re.MULTILINE | re.DOTALL
)
SERVICE_KEY_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]*):\s*$")


def close(a: float, b: float, tol: float = TOLERANCE) -> bool:
    return abs(a - b) <= tol


def parse_csv_blocks(
    text: str, failures: list[str]
) -> tuple[dict[str, int], dict[str, float]]:
    limits: dict[str, int] = {}
    disk: dict[str, float] = {}
    blocks = CSV_BLOCK_RE.findall(text)
    if not blocks:
        failures.append("预算文档中未找到任何 ```csv 代码块")
        return limits, disk

    seen_mem = False
    seen_disk = False
    for block in blocks:
        rows = [line.strip() for line in block.splitlines() if line.strip()]
        if not rows:
            continue
        header = [cell.strip() for cell in rows[0].split(",")]
        if header == ["service", "limit_mib"]:
            seen_mem = True
            for row in rows[1:]:
                cells = [cell.strip() for cell in row.split(",")]
                if len(cells) != 2:
                    failures.append(f"内存块行格式错误: {row!r}")
                    continue
                name, raw = cells
                if name in limits:
                    failures.append(f"内存块服务重复: {name}")
                    continue
                try:
                    limits[name] = int(raw)
                except ValueError:
                    failures.append(f"内存块数值非整数: {name}={raw!r}")
        elif header == ["item", "size_gib"]:
            seen_disk = True
            for row in rows[1:]:
                cells = [cell.strip() for cell in row.split(",")]
                if len(cells) != 2:
                    failures.append(f"磁盘块行格式错误: {row!r}")
                    continue
                name, raw = cells
                if name in disk:
                    failures.append(f"磁盘块条目重复: {name}")
                    continue
                try:
                    disk[name] = float(raw)
                except ValueError:
                    failures.append(f"磁盘块数值非浮点: {name}={raw!r}")
        else:
            failures.append(f"未知 csv 块表头: {header}")

    if not seen_mem:
        failures.append("未找到 service,limit_mib 代码块")
    if not seen_disk:
        failures.append("未找到 item,size_gib 代码块")
    return limits, disk


def check_memory_block(limits: dict[str, int], failures: list[str]) -> None:
    expected = set(EXPECTED_LIMITS_MIB)
    actual = set(limits)
    if actual != expected:
        missing = sorted(expected - actual)
        extra = sorted(actual - expected)
        if missing:
            failures.append(f"内存块缺少服务: {', '.join(missing)}")
        if extra:
            failures.append(f"内存块存在多余服务: {', '.join(extra)}")
    for name in sorted(expected & actual):
        want = EXPECTED_LIMITS_MIB[name]
        got = limits[name]
        if got != want:
            failures.append(f"内存限额不符: {name} 期望 {want} 实际 {got} (MiB)")

    total = sum(limits.values())
    if total != TOTAL_LIMIT_MIB:
        failures.append(
            f"内存限额合计不符: 期望 {TOTAL_LIMIT_MIB} 实际 {total} (MiB)"
        )
    if total > TOTAL_LIMIT_CEILING_MIB:
        failures.append(
            f"内存限额合计超上限: {total} > {TOTAL_LIMIT_CEILING_MIB} (MiB)"
        )


def check_disk_block(disk: dict[str, float], failures: list[str]) -> None:
    actual = set(disk)
    full_expected = RESIDENT_ITEMS | EXTRA_ITEMS
    if actual != full_expected:
        missing = sorted(full_expected - actual)
        extra = sorted(actual - full_expected)
        if missing:
            failures.append(f"磁盘块缺少条目: {', '.join(missing)}")
        if extra:
            failures.append(f"磁盘块存在多余条目: {', '.join(extra)}")

    resident_present = RESIDENT_ITEMS & actual
    resident_sum = sum(disk[name] for name in resident_present)
    if resident_present == set(RESIDENT_ITEMS) and not close(
        resident_sum, RESIDENT_SUM_GIB
    ):
        failures.append(
            f"常驻分项合计不符: 期望 {RESIDENT_SUM_GIB:.2f} 实际 {resident_sum:.2f} (GiB)"
        )

    if "slack" in disk and not close(disk["slack"], SLACK_GIB):
        failures.append(f"余量不符: 期望 {SLACK_GIB:.2f} 实际 {disk['slack']:.2f} (GiB)")

    if resident_present == set(RESIDENT_ITEMS) and "slack" in disk:
        combined = resident_sum + disk["slack"]
        if not close(combined, RESIDENT_PLUS_SLACK_GIB):
            failures.append(
                "常驻+余量不符: "
                f"期望 {RESIDENT_PLUS_SLACK_GIB:.2f} 实际 {combined:.2f} (GiB)"
            )

    if "weekly_temp" in disk:
        weekly = disk["weekly_temp"]
        if not close(weekly, WEEKLY_TEMP_GIB):
            failures.append(
                f"周任务临时不符: 期望 {WEEKLY_TEMP_GIB:.2f} 实际 {weekly:.2f} (GiB)"
            )
        if "slack" in disk and weekly > disk["slack"]:
            failures.append(
                f"周任务临时超过余量: {weekly:.2f} > {disk['slack']:.2f} (GiB)"
            )


def parse_compose(
    text: str, failures: list[str]
) -> tuple[list[str], dict[str, str], list[str]]:
    """解析 services 全部服务名、mem_limit 原文、kafka 的 KAFKA_HEAP_OPTS 列表。

    G0-K：服务名全集必须被看到；deploy/limits 等资源声明出现即记录失败。
    """
    service_names: list[str] = []
    mem_raw: dict[str, str] = {}
    heap_values: list[str] = []
    in_services = False
    service: str | None = None
    lines = text.splitlines()

    index = 0
    while index < len(lines):
        raw = lines[index]
        line = raw.rstrip()
        stripped = line.strip()
        index += 1

        if not stripped or stripped.startswith("#"):
            continue

        if FORBIDDEN_RESOURCE_KEY_RE.match(stripped):
            failures.append(
                f"compose 第 {index} 行使用未纳入预算模型的资源声明 "
                f"「{stripped}」（deploy/limits/resources 等一律拒绝）"
            )
            continue

        indent = len(line) - len(line.lstrip(" "))
        if indent == 0:
            in_services = stripped == "services:"
            service = None
            continue
        if not in_services:
            continue

        if indent == 2:
            match = SERVICE_KEY_RE.match(stripped)
            if match:
                service = match.group(1)
                if service in service_names:
                    failures.append(f"compose 服务重复声明: {service}")
                service_names.append(service)
            continue
        if service is None or indent < 4:
            continue

        if indent == 4:
            mem_match = re.match(r"^mem_limit:\s*(.*)$", stripped)
            if mem_match:
                value = mem_match.group(1).strip()
                if value:
                    mem_raw[service] = value.strip('"').strip("'")
                else:
                    # 块样式（少见）：取后续更深缩进行，忽略空行。
                    while index < len(lines):
                        nxt = lines[index]
                        nxt_stripped = nxt.strip()
                        nxt_indent = len(nxt) - len(nxt.lstrip(" "))
                        if nxt_stripped and nxt_indent <= indent:
                            break
                        index += 1
                        if nxt_stripped:
                            mem_raw[service] = nxt_stripped.strip('"').strip("'")
                            break
                    if service not in mem_raw:
                        failures.append(f"compose 服务 {service} 的 mem_limit 为空")
            continue

        if service == "kafka" and re.match(r"^KAFKA_HEAP_OPTS:", stripped):
            value = stripped.split(":", 1)[1].strip()
            if not value:
                collected: list[str] = []
                while index < len(lines):
                    nxt = lines[index]
                    nxt_stripped = nxt.strip()
                    nxt_indent = len(nxt) - len(nxt.lstrip(" "))
                    if nxt_stripped and nxt_indent <= indent:
                        break
                    index += 1
                    if nxt_stripped:
                        collected.append(nxt_stripped)
                value = " ".join(collected)
            heap_values.append(value.strip('"').strip("'"))

    if not mem_raw and "mem_limit" not in text:
        failures.append("compose 中未解析到任何 mem_limit")
    return service_names, mem_raw, heap_values


def parse_mem_mib(raw: str) -> int | None:
    """仅接受 m/M 单位（compose 限额口径）；其他单位返回 None。"""
    match = re.fullmatch(r"(\d+)[mM]", raw.strip())
    if not match:
        return None
    return int(match.group(1))


def check_overlay(overlay_path: Path, failures: list[str]) -> None:
    """G0-M / G0-O：overlay 只允许 profile/env 语义；出现资源声明键即失败并给行号。

    - PyYAML 可用：``yaml.compose`` 拿到带行号的节点树，递归检查任意层级的
      禁用键与 ``<<`` 合并键（锚点/别名/Docker ``x-*`` 扩展一视同仁）；
      解析失败即 FAIL（不允许以非 YAML 形式夹带资源声明）。
    - PyYAML 不可用：回退行扫描（覆盖引号键与冒号前空格），打印警告说明
      锚点/合并键可能漏检。
    文件缺失仅警告（非失败），便于在未引入 overlay 的环境中复用本脚本。
    """
    if not overlay_path.exists():
        print(f"WARN: overlay {overlay_path} 不存在，跳过 overlay 资源声明检查（非失败）")
        return
    try:
        text = overlay_path.read_text(encoding="utf-8")
    except OSError as exc:
        failures.append(f"无法读取 overlay {overlay_path}: {exc}")
        return
    if yaml is not None:
        scan_overlay_yaml(text, overlay_path, failures)
    else:
        print(
            "WARN: PyYAML 不可用，overlay 检查回退为行扫描"
            "（回退模式，锚点/合并键可能漏检；CI 会安装 pyyaml==6.0.3）"
        )
        scan_overlay_lines(text, failures)


def scan_overlay_yaml(
    text: str, overlay_path: Path, failures: list[str]
) -> None:
    """结构化递归扫描 overlay 的 YAML 节点树（禁用键 + 合并键，带路径/行号）。"""
    try:
        documents = list(yaml.compose_all(text, Loader=yaml.SafeLoader))
    except yaml.YAMLError as exc:
        failures.append(
            f"overlay {overlay_path} YAML 解析失败（不得夹带非 YAML 内容）: {exc}"
        )
        return
    visited: set[int] = set()
    for doc_index, root in enumerate(documents, start=1):
        if root is not None:
            scan_overlay_node(root, (), doc_index, failures, visited)


def scan_overlay_node(
    node,
    path: tuple[str, ...],
    doc_index: int,
    failures: list[str],
    visited: set[int],
) -> None:
    if id(node) in visited:
        return
    visited.add(id(node))
    if isinstance(node, yaml.MappingNode):
        for key_node, value_node in node.value:
            if isinstance(key_node, yaml.ScalarNode):
                key = str(key_node.value)
                line = key_node.start_mark.line + 1
                if key == OVERLAY_MERGE_KEY:
                    failures.append(
                        f"overlay 第 {line} 行（文档 {doc_index}，路径 "
                        f"{format_overlay_path(path)}）使用 YAML 合并键「<<」"
                        "（合并可引入被禁资源声明，预算只认 base）"
                    )
                elif key in OVERLAY_FORBIDDEN_KEYS:
                    failures.append(
                        f"overlay 第 {line} 行（文档 {doc_index}，路径 "
                        f"{format_overlay_path(path + (key,))}）出现资源声明「{key}」"
                        "（mem_limit/deploy/limits/resources/mem_reservation/"
                        "memswap_limit/cpus 不得写入 docker-compose.prod.yml，"
                        "预算只认 base）"
                    )
                scan_overlay_node(value_node, path + (key,), doc_index, failures, visited)
            else:
                scan_overlay_node(key_node, path + ("<key>",), doc_index, failures, visited)
                scan_overlay_node(value_node, path + ("<value>",), doc_index, failures, visited)
    elif isinstance(node, yaml.SequenceNode):
        for index, item in enumerate(node.value):
            scan_overlay_node(item, path + (f"[{index}]",), doc_index, failures, visited)


def format_overlay_path(path: tuple[str, ...]) -> str:
    if not path:
        return "$"
    rendered = ""
    for part in path:
        if part.startswith("["):
            rendered += part
        else:
            rendered += ("." if rendered else "") + part
    return rendered or "$"


def scan_overlay_lines(text: str, failures: list[str]) -> None:
    """回退模式：逐行扫描禁用键与合并键（锚点目标跨文件引用可能漏检）。"""
    for index, raw in enumerate(text.splitlines(), start=1):
        stripped = raw.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if OVERLAY_FALLBACK_MERGE_RE.match(stripped):
            failures.append(
                f"overlay 第 {index} 行使用 YAML 合并键「{stripped[:60]}」"
                "（合并可引入被禁资源声明，预算只认 base）"
            )
            continue
        if OVERLAY_FALLBACK_KEY_RE.match(stripped):
            failures.append(
                f"overlay 第 {index} 行出现资源声明「{stripped[:60]}」"
                "（mem_limit/deploy/limits/resources/mem_reservation/"
                "memswap_limit/cpus 不得写入 docker-compose.prod.yml，预算只认 base）"
            )


def check_compose(
    service_names: list[str],
    mem_raw: dict[str, str],
    heap_values: list[str],
    failures: list[str],
) -> None:
    # G0-K：services 全集受控 —— 未知服务、重复服务、planned 出现却越界都失败。
    unknown = sorted(set(service_names) - COMPOSE_ALLOWED)
    for name in unknown:
        failures.append(
            f"compose 出现未登记服务: {name}（仅允许已落地 "
            f"{sorted(COMPOSE_PRESENT_EXPECTED)} 与 planned {sorted(COMPOSE_PLANNED_EXPECTED)}）"
        )

    for name, want in COMPOSE_PRESENT_EXPECTED.items():
        if name not in mem_raw:
            failures.append(f"compose 缺少服务或 mem_limit: {name}")
            continue
        got = parse_mem_mib(mem_raw[name])
        if got is None:
            failures.append(
                f"compose {name} mem_limit 单位不受支持: {mem_raw[name]!r}（应为 m/M）"
            )
        elif got != want:
            failures.append(
                f"compose {name} mem_limit 不符: 期望 {want}m 实际 {mem_raw[name]}"
            )

    for name, want in COMPOSE_PLANNED_EXPECTED.items():
        if name not in service_names:
            print(f"PLANNED: compose 尚未包含 {name}，按计划预留限额，跳过（非失败）")
            continue
        if name not in mem_raw:
            failures.append(
                f"compose planned 服务 {name} 已出现但缺少 mem_limit（期望 {want}m）"
            )
            continue
        got = parse_mem_mib(mem_raw[name])
        if got is None:
            failures.append(
                f"compose {name} mem_limit 单位不受支持: {mem_raw[name]!r}（应为 m/M）"
            )
        elif got != want:
            failures.append(
                f"compose {name} mem_limit 不符: 期望 {want}m 实际 {mem_raw[name]}"
                "（planned 一旦出现即纳入预算，不得跳过）"
            )
        else:
            print(f"PLANNED: compose 已包含 {name}，mem_limit={mem_raw[name]} 与预算一致")

    # V2-D10：kafka 按 planned 口径——仅在 compose 声明了 kafka 时校验堆配置。
    if "kafka" in service_names:
        if not heap_values:
            failures.append("compose kafka environment 缺少 KAFKA_HEAP_OPTS")
        else:
            if len(heap_values) > 1:
                failures.append(
                    f"compose kafka KAFKA_HEAP_OPTS 重复声明 {len(heap_values)} 次: {heap_values}"
                )
            heap_value = heap_values[-1]
            xmx_tokens = XMX_TOKEN_RE.findall(heap_value)
            if xmx_tokens != [KAFKA_HEAP_MARKER]:
                failures.append(
                    f"KAFKA_HEAP_OPTS 必须恰好包含一个 {KAFKA_HEAP_MARKER}，"
                    f"且不得出现其他 -Xmx: {heap_value!r}（实际 -Xmx 标记: {xmx_tokens}）"
                )


def main(argv: list[str] | None = None) -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    parser = argparse.ArgumentParser(
        description="校验 E14 资源预算文档与 docker-compose 限额"
    )
    parser.add_argument(
        "--root",
        type=Path,
        default=Path(__file__).resolve().parents[1],
        help="仓库根目录（默认脚本上两级）",
    )
    parser.add_argument("--budget", type=Path, help="预算文档路径（覆盖默认）")
    parser.add_argument("--compose", type=Path, help="compose 文件路径（覆盖默认）")
    parser.add_argument(
        "--overlay",
        type=Path,
        help="prod overlay 路径（覆盖默认 platform/docker-compose.prod.yml；缺失仅警告）",
    )
    args = parser.parse_args(argv)

    budget_path = args.budget or args.root / "docs" / "RESOURCE_BUDGET_20261213.md"
    compose_path = args.compose or args.root / "platform" / "docker-compose.yml"
    overlay_path = args.overlay or args.root / "platform" / "docker-compose.prod.yml"

    failures: list[str] = []

    try:
        budget_text = budget_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"FAIL: 无法读取预算文档 {budget_path}: {exc}")
        return 1
    try:
        compose_text = compose_path.read_text(encoding="utf-8")
    except OSError as exc:
        print(f"FAIL: 无法读取 compose {compose_path}: {exc}")
        return 1

    limits, disk = parse_csv_blocks(budget_text, failures)
    check_memory_block(limits, failures)
    check_disk_block(disk, failures)
    service_names, mem_raw, heap_values = parse_compose(compose_text, failures)
    check_compose(service_names, mem_raw, heap_values, failures)
    check_overlay(overlay_path, failures)
    heap_value = heap_values[-1] if heap_values else None

    if failures:
        print(f"BUDGET FAIL: {len(failures)} 项")
        for reason in failures:
            print(f"FAIL: {reason}")
        return 1

    mem_total = sum(limits.values())
    resident_sum = sum(disk[name] for name in RESIDENT_ITEMS)
    print("BUDGET PASS")
    print(f"内存限额合计: {mem_total} MiB (上限 {TOTAL_LIMIT_CEILING_MIB} MiB)")
    print(
        f"常驻合计: {resident_sum:.2f} GiB; 余量: {disk['slack']:.2f} GiB; "
        f"常驻+余量: {resident_sum + disk['slack']:.2f} GiB"
    )
    print(f"周任务临时: {disk['weekly_temp']:.2f} GiB (从余量借位，任务后删除)")
    print(
        "compose 限额: "
        + ", ".join(
            f"{name}={raw}" for name, raw in sorted(mem_raw.items())
        )
    )
    if heap_value:
        print(f"Kafka 堆: KAFKA_HEAP_OPTS={heap_value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

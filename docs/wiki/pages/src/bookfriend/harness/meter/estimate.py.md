# src/bookfriend/harness/meter/estimate.py
- sha256: 419fa9e797625d656c454c8f2ff82177d7e396368b619006fc20d5cfbe958c36
- category: code
- loc: 60
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 以字符数启发式估算 token 数，镜像 DSH 的计量规则，不调用真实 tokenizer。
- 对文本、内容块、单条消息、消息序列与工具定义分别给出估算函数。
- 为 `TokenMeter` 提供底层的可复用纯函数。

## 关键实现
- `estimate_text`（L9-L12）：空串返回 0，否则 `(len + 3) // 4`，即 4 字符约 1 token 向上取整。
- `estimate_block`（L15-L22）：`tool-call` 块按 `4 + estimate_text(name) + estimate_text(arguments)`（L17-L20）；其他块按 `4 + estimate_text(text)`（L21-L22），即每块固定 4 token 结构开销。
- `estimate_message`（L25-L33）：content 非 list 时直接返回 4（L27-L28）；`system` 角色且 blocks 为空返回 0（L29-L30）；否则 `4 + Σ estimate_block`，非 dict 块被跳过（L31-L33）。
- `estimate_messages`（L36-L37）：对序列求和。
- `estimate_tools`（L40-L51）：优先调用工具的 `to_record()`（L43），再以 `json.dumps(ensure_ascii=False, separators=(",",":"), sort_keys=True)` 规范化编码（L44-L49），每项计 `estimate_text(encoded) + 4`。
- `__all__`（L54-L60）：导出五个估算函数。

## 依赖与契约
- 仅依赖标准库 json 与 typing；入参为普通 Mapping/Sequence，不绑定具体消息类。
- 契约要点：块结构固定加 4、消息固定加 4、工具项固定加 4，估算值恒为非负整数且对文本长度单调不减。
- `sort_keys` 与紧凑分隔符保证同一工具定义无论键序都得到同一估算值，便于缓存与对账。
- 调用方：`meter/meter.py` 的 `TokenMeter`（L32、L42、L120-L121）与 `meter/__init__.py`（L3-L9）再导出。

## 风险与边界
- 纯字符启发式，对中日韩文本与代码的 token 密度偏差明显；注释只称"镜像 DSH 启发式"，不保证与真实计费一致。
- `arguments` 若已是 dict 会被 `str()` 成 Python repr（L19），与 JSON 编码长度不同，估算随表示形式漂移。
- `content` 不是 list 的消息一律记 4（L27-L28），字符串形式内容被低估。
- `estimate_tools` 使用 `hasattr` 鸭子判定 `to_record`（L43），非可序列化对象的 `json.dumps` 会抛 TypeError，无兜底。

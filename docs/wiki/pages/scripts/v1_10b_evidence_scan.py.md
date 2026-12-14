# scripts/v1_10b_evidence_scan.py

- sha256: 061344277acad1e207b221ff0d6f5735ba74cec28e920277afe44dafe1c201ca
- category: code
- loc: 70
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

C9 证据卫生扫描：只扫 `docs/harness-v1/V1-10b-*.json|jsonl` 证据文件，检测 api key、Bearer 令牌、signature 字段、`"prompt":` 与 api_key 字段五类模式，命中即 failed；用量计数（如 `prompt_tokens`）属指标而非提示内容，按 D-80 不计入（L2-L7 docstring）。写 `docs/harness-v1/V1-10b-evidence-scan.json`，无命中返回 0（L66）。

## 关键实现

- `PATTERNS`（L21-L27）：`\bsk-[A-Za-z0-9_-]{16,}`、`Bearer\s+[A-Za-z0-9._-]{12,}`、带引号键的 `signature`/`x-signature`、`"prompt"\s*:`、带引号的 `api_key`/`api-key` 字段（后两者大小写不敏感）。
- 文件集（L33-L37）：`docs/harness-v1` 下 glob `V1-10b-*`，仅保留后缀 `.json`/`.jsonl`，排序后遍历。
- 扫描（L38-L50）：整文件 `read_text(utf-8)`，对每个模式 `finditer`，用已扫描前缀中的换行数换算 1-based 行号（L43），命中记为 `{file, line, pattern}`，不记录命中内容。
- 产物（L51-L61）：UTC `generatedAt`、provenance、`status`（无命中即 passed）、`scanned` 文件清单、`hits`。
- 输出（L62-L66）：打印 `evidence scan status=... files=N hits=M` 与产物路径，命中非空返回 1。

## 依赖与契约

依赖 `evidence_provenance`（L18，脚本目录隐式进 sys.path）与 `docs/harness-v1` 目录存在；写 `docs/harness-v1/V1-10b-evidence-scan.json`（L19）。扫描范围按文件名前缀硬编码，设计上只覆盖 V1-10b 证据（L4-L6）。

## 风险与边界

- 阈值是启发式：`sk-` 至少 16 位、Bearer 至少 12 位，短密钥或其它形态令牌不会命中；`"prompt":` 只按 JSON 键文本匹配，键名近似（如 `prompts`）不命中。
- 文件按 utf-8 严格解码，非 UTF-8 内容会抛 UnicodeDecodeError 而非记为失败，且不写产物。
- 其它前缀证据（V1-11a 等）不在扫描范围内，也不会输出"未覆盖"提示，属静默跳过。
- 命中只报位置不报内容，定位后仍需人工回读文件确认是否为真实泄漏。

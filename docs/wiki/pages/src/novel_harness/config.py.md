# src/novel_harness/config.py

- sha256: 150d7c1b61eba47d347f4359b9eb4a783ea8843bbd6a7a2b0cdc7a80470eb0e9
- category: code
- loc: 115
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

供应商与模型的静态配置层：加载 `.env`、把环境变量解析为不可变的 `ProviderConfig`、维护模型别名到真实模型 ID 的映射，并给出未知 provider/别名的报错。

## 关键实现

- 项目根（L7）：`PROJECT_ROOT = Path(__file__).resolve().parents[2]`，按源码布局回溯两级得到仓库根。
- 极简 dotenv（L10-L18）：跳过空行、`#` 注释与无 `=` 行；`split("=", 1)` 后左右去空白并去掉成对引号；写入用 `os.environ.setdefault`，不覆盖已有环境变量。
- 加载顺序（L21-L25）：`cwd/.env` → 仓库根 `.env` → `cwd/.env.deepseek` → 仓库根 `.env.deepseek`，配合 setdefault 形成“先加载者胜、真实环境变量最高优先”。
- 数据结构（L28-L45）：`ProviderConfig` 冻结字段为 name、api_key、base_url、timeout、max_retries、max_output_tokens、stream_timeout（默认 0.0）；`ModelSpec` 为 alias、provider、model、supports_web_search（默认 True）、display_name。
- 模型表（L48-L61）：`mimo-flash`→`mimo-v2.6-flash`、`mimo-pro`→`mimo-v2.6-pro`、`deepseek-flash`→`deepseek-flash`、`deepseek-pro`→`deepseek-v4-pro`。
- 流式超时（L64-L73）：读 `<PROVIDER>_STREAM_TIMEOUT`，非空且可解析为正数则采用，否则回退 `timeout * 3.0`。
- 供应商配置（L76-L108）：每次调用先 `load_env()`；mimo 与 deepseek 分别默认 `https://api.xiaomimimo.com/v1`、`https://api.deepseek.com`（`rstrip("/")` 去尾斜杠）、timeout 120、重试 10、输出上限 65536；未知 provider 抛 `ValueError`（L108）。
- 别名解析（L111-L115）：`get_model` 命中 `MODELS` 否则把 `KeyError` 转成 `ValueError`。

## 依赖与契约

- 只依赖标准库 `os`、`dataclasses`、`pathlib`；`load_env`/`get_provider_config` 被上层装配代码在取供应商配置前调用，形成“读配置即加载环境”的隐式契约。
- 环境变量名与 `.env.example` 的 MiMo/DeepSeek 段对应；`*_STREAM_TIMEOUT` 仅本文件读取，样例未列出。
- 返回值全为 frozen dataclass，调用方不能就地修改，只能重新调用获取。

## 风险与边界

- `float()`/`int()` 解析 `MIMO_TIMEOUT`、`*_MAX_RETRIES`、`*_MAX_OUTPUT_TOKENS` 时未捕获异常，非法值会以 `ValueError` 直接打断启动路径。
- `.env` 解析不支持 `export ` 前缀、行内注释与转义；值中的引号按首尾成对剥离，包含引号的密钥会被截断（未发现对应防护）。
- `PROJECT_ROOT` 依赖源码目录布局，安装到 site-packages 后将指向错误根目录，`.env` 查找随之失真。
- `api_key` 为空不校验，缺失密钥只在首次请求时暴露；`get_provider_config` 每次调用都重复读盘。
- 模型 ID 与上下文预算硬编码在本文件，未按模型区分 `supports_web_search` 之外的能力；该字段在本文件内无读取点。

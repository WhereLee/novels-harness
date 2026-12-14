# tests/test_profile.py
- sha256: c1df92741d4983d982ae607f01c454bad38c4b4e03eeda81ca3a20efe6d9dcc2
- category: test
- loc: 203
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖书籍画像 build_profile 的模型 JSON 解析与坏 JSON 回退。
- 验证短书启发式导航（人物、术语、边界）在模型输出为空对象时仍可用。
- 验证 apply_profile_note 对 preference/boundary/angle 的增删与版本递增、重复与空白输入返回 None。
- 验证 save_profile/load_profile 往返。

## 关键实现
- `FakeClient`（L20-L34）：chat 返回固定 content 的 LLMResponse（tokens 100/50、finish_reason=stop）并计数调用。
- `make_book`（L37-L48）：用 ingest_bytes 从三章文本导入书籍到 tmp_path/library，返回 novel_harness.book.Book。
- `test_build_profile_parses_agent_json`（L51-L80）：画像字段（genre、cast、confidence、boundaries）来自模型 JSON；summary() 不包含边界与外部作品名"射雕"。
- `test_build_profile_falls_back_on_bad_json`（L83-L94）：非 JSON 输出时 confidence=low、cast 为空、标题保留。
- `test_short_book_gets_heuristic_navigation`（L97-L124）：模型仅返回 "{}" 时启发式识别人物"林默"与术语"灯塔""纸条"，boundaries 非空，summary 含人物名。
- `test_agent_can_record_durable_profile_notes`（L127-L189）：preference 写入 overlay 且版本 1→2；boundary 追加后版本 3；angle 追加后版本 4；重复 preference 与纯空白返回 None；remove 删除指定 boundary；删除不存在项返回 None；按前缀移除 preference 生效。
- `test_profile_roundtrip`（L192-L203）：save_profile 后 load_profile 可恢复标题。

## 依赖与契约
- 依赖 bookfriend.profile（BookProfile、apply_profile_note、build_profile、load_profile、save_profile）、bookfriend.ingest.ingest_bytes、bookfriend.library.Library、novel_harness.book.Book。
- 依赖 harness.llm.compat.LLMResponse 作为客户端返回契约（content/tool_calls/annotations/prompt_tokens/completion_tokens/finish_reason）。
- 文件契约：画像持久化为 JSON 文件（测试中为 tmp_path/profile.json）。
- 无网络依赖，模型以 FakeClient 替身。

## 风险与边界
- 启发式断言绑定具体中文词组（林默/灯塔/纸条），启发式规则调整会破坏用例。
- FakeClient 忽略 messages 与 kwargs，未验证提示词内容或工具调用路径。
- 未覆盖画像损坏文件加载（load_profile 返回 None 的分支）。

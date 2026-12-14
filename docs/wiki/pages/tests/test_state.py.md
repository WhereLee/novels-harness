# tests/test_state.py
- sha256: 948adc08bb80745c93cd44c3761ab1c3b706dd2741060b0e609f5b06055d97db
- category: test
- loc: 74
- 依据: 本文件源码逐行阅读（代码优先）

## 职责
- 覆盖 chat_state 生成的对话状态字典：轮次规则、目标回退与对话账本字段。
- 验证首轮与追问轮使用不同的 turn_rule 文案，第二轮起规则恒定。
- 验证 goal 的优先级（显式目标优先于书名，书名优先于默认目标）与待办清单的按次复制。

## 关键实现
- `build`（L6-L17）：以 topic/turn/user_text/last_answer/last_tools/goal/book_title 默认值调用 chat_state，并支持 overrides 覆盖。
- `test_first_turn_and_follow_up_turn_use_different_rules`（L20-L27）：首轮 turn_rule 含"第一轮"、追问轮含"追问"，两者不相等。
- `test_every_turn_after_the_first_uses_the_follow_up_rule`（L29-L31）：turn=2 与 turn=7 的 turn_rule 相同。
- `test_goal_falls_back_to_the_book_title_when_empty`（L33-L38）：goal 为空且 book_title 为测试小说时，goal 包含书名且不等于 DEFAULT_GOAL。
- `test_goal_falls_back_to_the_generic_default_without_a_book_title`（L40-L41）：两者均空时 goal 等于 DEFAULT_GOAL。
- `test_explicit_goal_is_kept_even_with_a_book_title`（L44-L48）：显式 goal 原样保留，且不拼接书名。
- `test_state_carries_the_conversation_ledger_fields`（L51-L67）：topic/turn/user_position/ai_last_stance/last_tools 按入参映射，待办清单字段等于模块级待办常量，note 非空。
- 待办复制用例（L70-L74）：向首次结果的待办清单追加元素后，再次 build 的待办清单仍等于模块常量，验证每次调用返回独立副本而非共享可变对象。

## 依赖与契约
- 被测模块：bookfriend.state 的 chat_state，以及模块导出的默认目标常量与待办清单常量（首字母全大写命名）。
- 契约：返回字典键名 turn_rule、goal、topic、turn、user_position、ai_last_stance、last_tools、note，以及承载待办项清单的列表键。
- 无 fixture、网络或磁盘依赖。

## 风险与边界
- 断言依赖中文文案片段（"第一轮"、"追问"），提示词改写会直接打破。
- 未校验 state 的其它键与取值类型，字典扩展不会被发现。
- 待办清单只做整体相等比较，未覆盖条目裁剪、去重或动态生成的情形。

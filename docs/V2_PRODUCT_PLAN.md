# V2 产品计划：任意小说的私人书房

> 实施状态（第一版）：通用核心、上传切章、阅读档案、FastAPI + SSE、React 书房、
> 流式回答、ask_user、research 子 Agent、引用侧栏、会话恢复已落地。
> 未完成：EPUB、服务端硬取消、多人隔离、完整 Playwright E2E。

## 一句话

用户上传一本小说文本，agent 先读、再聊；每本书有自己的阅读档案和提示词，
agent 自己维护、自己进化，用户只负责聊天和回答必要的问讯。

## 核心原则

1. **主 Agent + 工具 + 子 Agent**
   - 主 Agent 决定查什么、读哪章、什么时候问用户、什么时候派子 Agent 做研究。
   - 工具是环境；事实必须回上传原文。
   - 子 Agent 只做证据研究，不替主 Agent 下结论。

2. **Agent 自导的提示词进化**
   - 每本书一个 `profile.json`：题材、风格、人物、术语、主题、边界、讨论角度。
   - Profile 由 agent 从上传文本生成，不要求用户手改。
   - 对话中 agent 可以问用户（ask），把回答写进自己的策略。
   - 变更版本化、可回滚、有原文依据。

3. **针对性优化，不做答案作弊**
   - 针对“这本书怎么读、怎么聊”，不针对“这套题怎么答”。
   - Profile 只做导航和风格，不作为证据。
   - 评测题 held out，不写进 prompt/profile。

4. **一本书、一个用户、一个主 Agent**
   - 不做多书混合、不做 Java 控制面、不做计费、不做通用多 Agent 平台。
   - 上传新书 = 新书房，旧书数据保留。

5. **没有新题库**
   - 不再扩 factbench，不再用 22 题当主评测。
   - 只保留用户最初给的对话/挑战题作为射雕 legacy 回归；
   - 新书用真实聊天验收，不生成题库。

## 用户流程

1. 打开应用 → 上传 `.txt` / `.md`。
2. 系统读取、检测编码、切章、建 manifest。
3. Agent 抽样阅读，生成“阅读档案”（可后台进行）。
4. 进入书房：书名、章节、聊天框。
5. 用户提问 → 主 Agent 查原文/读章/必要时问用户/必要时派研究子 Agent。
6. 回答流式出现；引用可点开原文。
7. 刷新/重启 → 会话恢复。
8. 用户说“太长了/别剧透/你太顺着我了” → agent 自己调整策略。

## 数据布局

```text
data/library/<book_id>/
  book.json              # 元数据、状态
  raw/
    manifest.json
    001_....txt
  profile.json           # agent 生成的阅读档案（版本化）
  memory/                # 可选：chapter_map / characters / scenes
  sessions/
    <session_id>.jsonl
    <session_id>.json
```

## 模块计划

### Phase 1：通用核心

- `library.py`：Library/BookRecord，按书 id 取路径。
- `Book` 去掉默认“射雕英雄传”；必须显式传书名/目录。
- `prompts.py`：`BASE_PROMPT` + `build_system_prompt(book, profile)`。
- `agent.py`：接受 `book`/`memory_root`/`profile`；去掉固定 `data/book_memory`。
- `tools.py`：工具描述用“本书”或书名，不写死射雕。
- `chat.py`：goal 由书名生成。
- `claims.py`：memory 路径参数化；关键词去射雕化。
- 引文过滤去掉“神雕”等具体书名。
- 射雕 legacy 数据/benchmark 不进入新书启动路径。

### Phase 2：上传与切章

- `ingest.py`：编码检测（UTF-8/GBK/UTF-16）、换行归一化、章节识别。
- 章节 regex：`第X章/回/节/卷`、`Chapter N`、Markdown 标题；没有则按长度切片段。
- 写 manifest；章节文件保留行号。
- 上传 API：同步 ingest，异步 profile。
- 失败：空文件、超大文件、乱码、无章节、重复标题。

### Phase 3：Agent 自导 Profile + Ask + 研究子 Agent

- `profile.py`：`BookProfile`、`ProfileBuilder`（抽样章节 → JSON）。
- Profile 字段：genre/style/cast/terms/themes/boundaries/angles/overlay/confidence。
- `ask_user` 工具：主 Agent 在关键不确定处暂停，前端内联问句。
- `research` 工具：子 Agent 只读原文，返回证据简报；主 Agent 决定怎么用。
- 版本化 profile；对话后可选 evolve。

### Phase 4：FastAPI + SSE

- 上传/书架/会话/消息/章节/引用接口。
- SSE 事件：status / tool / delta / ask / done / error。
- 会话持久化；刷新恢复。
- 错误 taxonomy：超时、限流、内容过滤、空回答、原始 XML、网络断开。

### Phase 5：React 前端

- 上传/书架 → 书房 → 聊天。
- 视觉：纸色/墨色/少量朱砂；无渐变/玻璃/emoji/仪表盘。
- 组件：UploadDropzone、BookShelf、ChatList、Composer、CitationDrawer、AskCard、StatusLine、ErrorBanner。
- 流式渲染不抖；长列表虚拟化；移动端输入不被键盘挡。
- 停止/重试/刷新恢复/引用回原文。

### Phase 6：稳定性和体验

- 真实浏览器 + 长会话 + 断网/超时/限流/内容过滤。
- 性能预算：首屏、输入延迟、流式帧率、50 轮滚动。
- 每轮 trace id；错误可复制诊断信息。
- 用一本代码里没出现过的书上传播放。

## 明确不做

- 不再新增 factbench 题目；22 题只作 legacy，不作主评测。
- 不做 50 题题库。
- 不做 Java/计费/多租户/多书混合。
- 不做用户手动编辑 prompt/profile 的配置面板。
- 不把 profile 当证据，不用模型记忆冒充原文。

## 验收

- 上传一本非射雕小说，prompt/UI/日志无射雕泄漏。
- 第一轮回答引用上传文本的章节/行号。
- 没有人物卡也能用 search/read 工作。
- Agent 能 ask，用户回答后继续。
- 子 Agent 能返回证据简报，主 Agent 不把子 Agent 当权威。
- 刷新恢复；引用可点开；错误可恢复。
- React 前端构建通过，移动端可用，视觉无 AI 模板感。
- 保留用户最初给的对话/挑战题做射雕 legacy 回归，不扩题。

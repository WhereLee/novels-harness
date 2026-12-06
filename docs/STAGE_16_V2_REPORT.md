# Stage 16：V2 私人书房（任意小说 + React）

## 目标

把项目从“射雕专用的 CLI harness”改成“用户上传任意小说、在 React 书房里聊天”。

关键约束：

- 不给新书套射雕的 prompt/人物卡/题库；
- 书内事实只认上传文本；
- 用户不编辑 prompt，agent 自己维护阅读档案；
- 主 Agent 调工具、必要时问用户、必要时派研究子 Agent；
- 前端不能有“AI 模板感”，错误要可恢复。

## 已落地

### 1. 通用运行时

- `Book` 不再默认“射雕英雄传”；必须显式书名，或数据目录里只有一本。
- `prompts.py` 改成 `build_system_prompt(title, profile_summary)`：
  - 只注入书名和阅读档案；
  - 删除射雕/神雕/金庸/人物示例；
  - 保留书友语气、分层、反迎合、证据规则。
- `BookFriendAgent` 接受 `book_title` / `profile` / `memory_root`；
- 引文护栏去掉具体书名；
- `ClaimChecker` 的 memory 路径参数化；
- `no-legacy` 测试扫描运行时模块，禁止射雕/神雕/黄药师/郭靖等词。

### 2. 上传与切章

- `ingest.py`：UTF-8/GBK/UTF-16 检测、换行归一化、章节识别。
- 支持 `第X章/回/节/卷`、`Chapter N`、Markdown 标题；
- 识别不到章节时按 9k 字切“片段”；
- 写 `manifest.json`、章节 txt、chapter_map、空人物/场景卡。
- `library.py`：`data/library/<book_id>/`、book.json、sessions。

### 3. 阅读档案（agent 生成）

- `profile.py`：抽样最多 6 章、每章前 70 行，调用一次模型生成 JSON：
  genre / style / cast / terms / themes / boundaries / angles / overlay / confidence。
- profile 明确只做导航，不作为证据；不写结局、不写答案。
- profile 失败/短文本 → 通用模式，不阻塞聊天。
- 用户反馈（太长/展开/别剧透/别和稀泥）会写回 overlay，version+1；
  不需要用户手改配置。
- 主 Agent 新增 `update_reading_profile` 工具：用户明确表达长期偏好时自己写入；
  用户撤销旧规则时用 `action=remove` 删除。工具更新后下一轮立即生效，
  研究子 Agent 没有这个权限。关键词启发式只作为兜底，且工具已更新时不再重复写。

### 4. Agent 编排

- `ask_user`：关键不确定处暂停，返回 `status=ask`；前端内联问句，用户回答后继续。
- `research`：只读原文的研究子 Agent，最多 6 次工具，返回证据简报；
  子 Agent 禁用 research/ask/web，防止递归和越权；父 Agent 计入 token。
- 流式输出：`ChatClient._chat_stream` 解析 SSE，最终答案 token 流式到前端。
- 原有 source/quote/claim 护栏保留。

### 5. FastAPI + SSE

- `POST /api/books`：上传、切章，后台生成阅读档案。
- `GET /api/books` / `GET /api/books/{id}`：书架、章节、profile。
- `POST /api/books/{id}/sessions`：新会话。
- `GET /api/sessions/{id}`：消息 + turns + citations + pending ask。
- `POST /api/sessions/{id}/messages`：SSE：
  `status / delta / done / error / cancelled`。
- `POST /api/sessions/{id}/cancel`：停止后不把结果写进 session。
- `GET /api/books/{id}/chapters/{seq}`：引用侧栏读原文。
- `/api/health`：模型、provider、是否配置 key、前端是否已构建、library 路径。
- `/v1/models`。

### 6. React 书房

- 页面：上传/书架 → 书房 → 会话侧栏 → 聊天 → 引用侧栏。
- 上传：拖拽/选择、书名/作者、阶段提示、错误提示。
- 聊天：流式文本、工具状态、停止/重试、AskCard、引用按钮、刷新恢复。
- 视觉：纸色/墨色/少量朱砂；衬线正文；无渐变/玻璃/emoji/仪表盘。
- 文案去工程词：`agent 正在读` → `正在读`，`agent 的阅读档案` → `这本书的阅读档案`，
  `正在想` → `在翻书`，研究子 Agent 状态 → `在串几条线索`。
- 首次运行：没配模型 key 时，书架页直接给出 `.env` 配置提示。
- 移动端：侧栏抽屉 + 遮罩；输入框自适应；引用全屏。
- 性能：流式文本按 frame 批量更新；旧消息 memo；只在接近底部时自动滚动。

## 验证

### 自动测试

- `python -m pytest -q`：**81 passed**。
- `cd web && npm run build`：通过，JS 约 246 kB / gzip 77 kB。
- `no-legacy` 测试：运行时 12 个模块不含射雕/神雕/黄药师/郭靖/周伯通/黄蓉/欧阳锋/杨康/金庸。

### 手工端到端

用一本代码里没出现过的测试书《雾中的灯塔》（3 章，58 字）走通：

1. 上传 → 切 3 章；
2. 阅读档案任务完成（短文本回退 low/通用）；
3. 问“林默在第一章做了什么？”→ 回答引用第 1 章第 1 行；
4. 问“纸条上写了什么？”→ 回答引用第 2 章；
5. 问“灯塔为什么不亮？”→ token 流式出现，最后带“原文 · 2 处”；
6. 点引用 → 侧栏显示第 1 章原文；
7. 刷新 → 会话/引用仍在；
8. 让主 Agent 派 research 子 Agent 串三章线索 → 子 Agent 返回章节/行号/原文简报，主 Agent 区分“原文写的/推断”。

用较大合成文本验证 profile：

- genre=悬疑/推理，cast=林默，terms=灯塔/旧书店/纸条/海雾，boundaries 能识别“样本重复/不要臆造结局”。

### 前端质量

- Lighthouse（书房页 + 聊天页）：Accessibility **100**、Best Practices **100**、SEO **100**。
- 6 秒流式交互 trace：0 个 >50ms 长任务，最大 RunTask 17.7ms。
- 浏览器 console：0 error。
- 移动端 390×844 与桌面 1440×900 实际浏览器检查：侧栏抽屉、遮罩、输入框、
  引用抽屉、书架和聊天布局可用；移动端侧栏已改为不透明，避免聊天内容透出。
- 上传通过真实浏览器 E2E：选择文件、自动填书名、生成档案、进入聊天、
  首轮回答带原文引用。浏览器 console 无报错。
- `ask_user` 现场验证：暂停 → AskCard → 用户选项/自由回答 → 继续回答；
  ask 轮在历史里只存问题本身，不再把“（我问：…）”这种界面提示喂回模型。
- 短文本/模型空档案时，用启发式抽取人物和术语补足导航；档案仍标 low，
  并明确“只作导航，不是原文证据”。
- 两轮自检后的浏览器自动化（Playwright + 本机 Chrome，种子书/会话，不走上传）：
  打开书、AskCard、点“其他”只聚焦输入框不发消息、切会话、打开引用、
  切换多条引文、Escape 关闭并把焦点还给引用按钮、新建对话、移动端侧栏、
  console 无报错。
- 另跑一次真实流式回答：输入问题 → 出现“停止” → 回答完成 → 引用按钮出现，
  console 无报错。
- 档案工具现场验证：用户说“以后别剧透；先给判断，最多两三段”，agent 调
  `update_reading_profile`，档案 version 1→2；下一轮拒绝剧透。
  用户说“把不剧透删掉”，agent 用 `action=remove` 删除旧条目并保留长度偏好，
  version 继续递增。
- 引文护栏误报修复：模型在解释“我没写引文”时引用了自己的话，不再被当成
  书内引文追加“待核”说明；真正带“原文说……”的短引文仍会触发检查。

## 已知限制

1. 只支持 `.txt` / `.md`；EPUB、PDF 未做。
2. 阅读档案是抽样生成；短文本/占位文本会回退通用模式。
3. `cancel` 只阻止结果入库，不能中断已经在跑的 provider 请求。
4. 流式响应的 token usage 可能为 0；UI 不展示 usage，不影响聊天。
5. 单用户、本地文件；没有登录、多租户、计费。
6. 自动测试覆盖 API/ingestion/profile/guards；浏览器 E2E 目前是本地
   Playwright 脚本（依赖本机 Chrome，未加进 package.json/CI）。
7. 桌面 1440×900 与移动 390×844 已用真实浏览器检查；更窄的 320px 视口未专门测。
8. 射雕 legacy benchmark 仍在仓库里，但不进入新书启动路径。

## 运行

```bash
pip install -e ".[dev]"
cd web && npm install && npm run build && cd ..
PYTHONPATH=src python -m bookfriend serve --port 8000
```

打开 <http://127.0.0.1:8000>。

开发：`PYTHONPATH=src python -m bookfriend serve` + `cd web && npm run dev`。

## 下一阶段

1. 用真实小说（用户自己的书）做第一次长会话，记录切章/检索/profile 失败；
2. 加 EPUB/编码预览；
3. 加 Playwright E2E：上传、聊天、停止、刷新、引用、移动端；
4. 服务端硬取消 / SSE 断线重连；
5. 如果真实使用稳定，再考虑多书/API/部署。

## 验收

- 上传一本非射雕小说，prompt/UI 无射雕泄漏；
- 第一轮引用上传文本，不靠模型记忆；
- 流式、引用、刷新、停止/重试可用；
- Lighthouse 100/100/100；
- 81 tests + web build 通过。

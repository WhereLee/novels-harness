# 01 · 系统分层、包归属与启动模型

> 本页回答：DSH 在运行时由哪些层组成？每个 package group 拥有什么、不拥有什么？依赖方向是什么？一次 `dsh` 启动到底发生了什么？新能力应该挂在哪里？
>
> 研究对象：`C:\Users\lrs\Desktop\btxt\dsh-src`，commit `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`（`0.2.3-alpha.4`）。所有路径相对仓库根目录。
>
> 配套页：[02-composition.md](02-composition.md) 解释 Cordis/Service、plugin row、profile/bundle/patch、scope/isolation、lifecycle 与配置优先级。本页只建立“地图”，不展开机制细节。
>
> 行文约定：未标 `【判断】` 的机制描述以紧随其后的 `**Evidence**` 源码片段为准；`【判断】` 是我的解释或归纳，不是源码直接陈述。

---

## 1. 结论摘要

| # | 结论 | 证据 |
|---|---|---|
| 1 | DSH 没有一个为 web/headless/sdk 分别编译的“应用核心”；可执行入口只有 `dsh` launcher，产品差异由 profile + bundle patch 层决定。 | `apps/cli/src/bin.ts:26-51`；`packages/util/official-bundles/src/bundles.ts:9-26` |
| 2 | 整棵运行时是一棵 Cordis 插件树：`new Context()` 建根，Loader 读取 entry list，每个 entry 导入一个插件模块并创建 Fiber。 | `packages/boot/app-boot/src/index.ts:1360-1390`；`vendor/loader/src/config/entry.ts:263-276` |
| 3 | `packages/core` 拥有 Session 定义、Agent 接口、Tool registry、System Prompt 与默认 loop；`packages/session` 拥有持久化、projection、查询等“数据面”。 | `packages/core/agent/src/index.ts:291-305`；`packages/session/session-persistence/src/index.ts:160-166` |
| 4 | `packages/api` 是 Host 侧 Remote/BFF，`packages/host` 是 HTTP 与 OS 宿主服务，`apps/web` 只是浏览器 bundle 的构建入口；三者不是同一层。 | `packages/api/gateway/src/index.ts:220-250`；`packages/host/webserver/src/index.ts:42-45`；`apps/web/src/main.ts:1-3` |
| 5 | 扩展包依赖 Service Definition，而不是具体 Provider；替换 Provider 不需要改 Consumer。 | `packages/fs/tool-fs/package.json:43-50`；`packages/fs/fs/src/index.ts:115-118`；`packages/fs/fs-sandbox/src/index.ts:47-56` |
| 6 | 启动顺序是：launcher 解析参数 → 载入 profile → 叠加 patch 层 → `new Context()` + Loader → 挂 `cordis:include` → 等 Loader settle → audit required entries。 | `apps/cli/src/profile-boot.ts:303-351`；`packages/boot/app-boot/src/index.ts:1305-1319` |

---

## 2. 分层图

```text
┌──────────────────────────────────────────────────────────────────────┐
│ L5  apps/                                                           │
│     apps/cli  = 唯一 Node launcher（profile 选择、patch、dump）        │
│     apps/web  = 浏览器 bundle 的 vite 构建入口，不含 Host 启动逻辑      │
├──────────────────────────────────────────────────────────────────────┤
│ L4  composition/                                                     │
│     packages/boot    = app-boot / hmr / config-editor / plugin-manager│
│     packages/bundle  = base / web-app / headless / sdk-app / ...      │
│     packages/preset  = 每个 Agent 的声明式能力组合                     │
├──────────────────────────────────────────────────────────────────────┤
│ L3  product surfaces/                                                │
│     packages/api     = Host 侧 Typert Remote（session/job/... 控制器）│
│     packages/host    = webserver / frontend-static / picker / ...     │
│     packages/client  = 浏览器半边（connection / shell / ui-*）         │
│     packages/session = 持久化、projection、query、title、telemetry     │
├──────────────────────────────────────────────────────────────────────┤
│ L2  capabilities & providers/                                        │
│     core/agent-loop、llm/llm-deepseek、fs/fs-local|sandbox、          │
│     shell/bash-*|pwsh-*、sandbox/sandbox-local、session-persistence-* │
├──────────────────────────────────────────────────────────────────────┤
│ L1  contracts (Service Definitions) & core spine/                    │
│     core/agent、core/tools、core/system-prompt、core/session、        │
│     core/session-data、core/scope、llm/llm、fs/fs、sandbox/sandbox    │
├──────────────────────────────────────────────────────────────────────┤
│ L0  vendor/cordis/                                                   │
│     Context / Service / Fiber / Events / Loader / Include / Group    │
└──────────────────────────────────────────────────────────────────────┘
```

读图方式：**下层不知道上层存在**。`vendor/cordis` 只依赖 `@deepseek-ai/cosmokit` 与 `@standard-schema/spec`，不依赖任何 DSH 产品包；产品差异全部由上层 composition 注入。

**Evidence** `vendor/cordis/package.json:47-50`

```json
  "dependencies": {
    "@standard-schema/spec": "^1.1.0",
    "@deepseek-ai/cosmokit": "workspace:~"
  }
```

【实现事实】L1 的“contract”是真实的 TypeScript 抽象类/接口，不是文档约定。例如 `ctx.fs` 的契约是 `abstract class FileSystem extends Service`：

**Evidence** `packages/fs/fs/src/index.ts:115-118`

```ts
export abstract class FileSystem extends Service {
  constructor(ctx: Context) {
    super(ctx, 'fs')
  }
```

L2 的 provider 直接继承契约并注册同一个 service key。`fs-sandbox` 的注释明确说“loading it INSTEAD OF `dsh-fs-local` ... is the whole swap”：

**Evidence** `packages/fs/fs-sandbox/src/index.ts:47-56`

```ts
/**
 * Sandbox-enforcing filesystem backend. Registers as `ctx.fs` (loading it
 * INSTEAD OF `dsh-fs-local`, together with a `ctx.sandboxPolicy`, is the whole
 * swap — the model-facing tools are untouched). Its configured default mode is
 * the capability fact exposed by {@link sandboxMode}; `dsh-tool-fs` resolves
 * each session's mode and cwd into a policy for every mutation, while an
 * approved escalation may stamp a strictly wider mode for one call.
 */
export class SandboxedFileSystem extends LocalFileSystem {
  static inject = ['sandboxPolicy']
```

【判断】这就是 DSH 架构的核心取舍：**能力边界由 service key 和抽象类定义，具体实现由 composition 选择**。因此“换一个文件系统后端”“换一个模型 provider”“换一个 Agent loop”在代码结构上是同一类操作，而不是三套特殊机制。

---

## 3. 包组与所有权

| 包组 | 拥有的东西 | 典型 `ctx` key / 产物 | 不负责 |
|---|---|---|---|
| `packages/core` | Session 定义与内存 store、Agent 接口与默认 loop、Tool registry、System Prompt、默认模型选择、scope | `ctx.sessions`、`ctx.sessionData`、`ctx.agents`、`ctx.agentLoop`、`ctx.tools`、`ctx.systemPrompt`、`ctx.agentDefaultModel` | 持久化后端、Web/HTTP、UI |
| `packages/session` | 持久化 seam/后端、projection、query、title、telemetry、checkpoint | `ctx.sessionPersistence`、`ctx.sessionProjections`、`ctx.sessionQuery` | Agent turn/step 的驱动逻辑 |
| `packages/api` | Host 侧 Remote 控制器与 Typert gateway | `ctx.typertGateway`、`ctx.remote.session` 等 | 浏览器 UI、模型调用 |
| `packages/host` | HTTP server、SPA 静态服务、目录选择、open-in-app、插件清单、产品 telemetry | `ctx.webServer`、`ctx.directoryPicker`、`pluginInventory/list` | Session/Agent 业务状态 |
| `packages/client` | 浏览器 shell、connection、slots、`ui-*` 插件（本页仅定位，不深读 UI） | 浏览器侧 `ctx.connection` 等 | Host 进程与模型调用 |
| `packages/preset` | 每个 Agent 的声明式 row 列表、选择与 revision | `ctx.agentPresets` | 具体工具/服务实现 |
| `packages/bundle` | 可安装的 patch 层（静态 YAML） | `dsh.bundle.patch` | 运行时代码（base 的 `src/index.ts` 只 `export {}`） |
| `packages/boot` | profile 解析、patch 叠加、Loader 启动、HMR、配置编辑、插件管理 | `profileContext`、`app-boot/*` 函数、`ctx.hmr`、`ctx.configEditor` | 具体产品能力 |
| `packages/util` | 低层工具与 data-only 包列表（brand、home paths、official bundles） | 若干 library / 常量 | 业务能力 |
| `apps/cli` | Node 进程入口、launcher 参数、profile boot、dump、plugin 转发 | `dsh` bin | 具体能力实现 |
| `apps/web` | 浏览器 bundle 构建（vite） | `dist/` 静态资源 | Host 启动与 HTTP 服务 |

### 3.1 core：契约 + 默认实现

`core/agent` 只声明 `ctx.agents` 和 `AgentFactory` 接口；默认实现 `core/agent-loop` 在运行时通过 `setFactory()` 挂进去。

**Evidence** `packages/core/agent/src/index.ts:291-305`

```ts
export class AgentRegistry extends Service {
  static inject = ['sessionProjections']

  private turnBoundaryProjectionHandle!: ProjectionHandle<TurnBoundaryProjection>
  private store = new Map<SessionId, AgentEntry>()
  private factory: FactorySlot | undefined
  private readonly initiators = new AsyncLocalStorage<Agent | undefined>()
  private readonly initiatorRuns = new AsyncLocalStorage<InitiatorRun>()
  private initiatorState: 'active' | 'closing' | 'disposed' = 'active'
  private activeInitiatorRuns = 0
  private initiatorDrain: PromiseWithResolvers<void> | undefined
  private initiatorDisposal: Promise<void> | undefined

  constructor(ctx: Context) {
    super(ctx, 'agents')
```

**Evidence** `packages/core/agent-loop/src/index.ts:283-311`

```ts
/** Concrete agent factory and driver service. */
export class AgentLoop extends Service implements AgentFactory {
  static inject = ['agents', 'sessions', 'llm', 'tools', 'systemPrompt', 'sessionProjections', 'sessionData']
```

```ts
  constructor(ctx: Context, config: Config) {
    super(ctx, 'agentLoop')
```

`core/tools` 和 `core/system-prompt` 同理：service 注册在 `ctx` 上，其他插件通过注册接口贡献内容。

**Evidence** `packages/core/tools/src/index.ts:113-144`

```ts
export class ToolsService extends Service implements ToolRegistry {
```
```ts
  constructor(ctx: Context) {
    super(ctx, 'tools')
```

**Evidence** `packages/core/system-prompt/src/index.ts:488-512`

```ts
export class SystemPrompt extends Service {
```
```ts
  constructor(ctx: Context, config: Config) {
    super(ctx, 'systemPrompt')
```

**Evidence** `packages/core/agent-default-model/src/index.ts:17-27`

```ts
declare module '@deepseek-ai/cordis' {
  interface Context {
    /** Default model selection for Agents created without an explicit model. */
    agentDefaultModel: AgentDefaultModelConfig
  }
}

/** Default model selection supplied by plugin configuration. */
export interface Config {
  /** Registered provider route. */
  provider: Volatile<string>
```

### 3.2 session：持久化数据面

`core/session-store` 提供内存中的 `ctx.sessions`，明确不实现持久化；持久化由 `packages/session` 的 `SessionPersistence` seam 承担。

**Evidence** `packages/core/session-store/src/index.ts:586-593`

```ts
/**
 * In-memory session store (`ctx.sessions`).
 *
 * Persistence is intentionally not implemented here — the agent lifecycle
 * attaches a session-log writer to each published session's write handle;
 * a session published outside that lifecycle persists nothing.
 */
export class SessionStore extends Service implements SessionStoreInterface {
```

**Evidence** `packages/session/session-persistence/src/index.ts:160-166`

```ts
export abstract class SessionPersistence extends Service {
  /** Process-local instance identity, stable through Context proxies and distinct after service replacement. */
  readonly identity: symbol = Symbol('sessionPersistence')

  constructor(ctx: Context) {
    super(ctx, 'sessionPersistence')
  }
```

【判断】“core/session-store”与“session/session-persistence”是**两个不同的所有权**：前者是活 Session 的内存索引和生命周期，后者是写入磁盘的耐久化 seam。把它们混成一个“session 包”会丢失这层边界。

### 3.3 api：Host 侧 Remote/BFF

`ctx.typertGateway` 是 Host 侧的 RPC 调度器；它不实现 session 业务，业务由 `session-controller` 等控制器提供。

**Evidence** `packages/api/gateway/src/index.ts:215-250`

```ts
/**
 * Resolve strict generated definitions or conservative SRC markers against
 * current Cordis Services and Typert providers.
 * @typert service typertGateway
 */
export class TypertGatewayService extends Service implements TypertGateway {
  static inject = ['typert', 'remoteAccess']
```
```ts
  constructor(ctx: Context, config: Config) {
    super(ctx, 'typertGateway')
```

### 3.4 host：HTTP 与 OS 宿主服务

`ctx.webServer` 是命名路由/升级/fallback 的 HTTP 载体；它不提供 SPA 内容，SPA 由 `frontend-static` 通过 fallback seat 提供。

**Evidence** `packages/host/webserver/src/index.ts:42-45`

```ts
declare module '@deepseek-ai/cordis' {
  interface Context {
    webServer: WebServer
  }
```

**Evidence** `packages/bundle/web-app/src/index.ts:123-131`

```ts
function resolveDistIndex(): string {
  try {
    return join(dirname(require.resolve('@deepseek-ai/dsh-web-frontend/package.json')), 'dist', 'index.html')
  } catch {
    throw new Error('web-app: @deepseek-ai/dsh-web-frontend is not resolvable from this composition')
  }
}
```

**Evidence** `packages/bundle/web-app/src/index.ts:216`

```ts
  ctx.plugin(FrontendStatic, { distIndex: internals.resolveDistIndex() })
```

### 3.5 bundle：静态 patch，不是运行时库

`dsh-base` 的 `src/index.ts` 不导出任何运行时 API；它的“实体”是 `cordis.patch.yml`，由 `package.json` 的 `dsh.bundle.patch` 声明。

**Evidence** `packages/bundle/base/src/index.ts:1-9`

```ts
/**
 * @deepseek-ai/dsh-base — the shared dsh core as a profile bundle. The
 * package's substance is `cordis.patch.yml`, declared by the `dsh.bundle.patch`
 * manifest field and resolved by the profile composer through that field;
 * this module carries no runtime API.
 * @module @deepseek-ai/dsh-base
 */

export {}
```

**Evidence** `packages/bundle/base/package.json:34-38`

```json
  "dsh": {
    "bundle": {
      "patch": "./cordis.patch.yml"
    }
  },
```

一个 bundle 也可以声明**有序的多个 patch 文件**，例如 `web-app` 先应用 `cordis.patch.yml`，再应用四个 preset 文件：

**Evidence** `packages/bundle/web-app/package.json:49-59`

```json
  "dsh": {
    "bundle": {
      "patch": [
        "./cordis.patch.yml",
        "./presets/standard.patch.yml",
        "./presets/ptc.patch.yml",
        "./presets/minimal.patch.yml",
        "./presets/cordis.patch.yml"
      ]
    }
  },
```

### 3.6 preset：按 Agent 组合

`agent-preset` 本身是一个普通插件 row；它把自己的 `config.plugins` 交给 `ctx.agentPresets`，由 registry 在独立 scope 里挂成一棵子树。

**Evidence** `packages/preset/agent-preset/src/index.ts:11-29`

```ts
/** Registers child plugin configuration without owning Agents using older revisions. */
export default class AgentPreset {
  static inject = ['agentPresets']
  /** Preserve child expressions until their own plugins activate. */
  static readonly [EntryGroup.key] = true
  static Config: z<Config> = z.object({
    id: z.string().required(),
    name: z.string(),
    description: z.string(),
    order: z.number(),
    // Cordis owns individual plugin schemas; the registry validates entry structure.
    plugins: z.array(z.any()).required(),
  }) as z<Config>

  constructor(private readonly ctx: Context, private readonly config: Config) {}

  async* [Service.init]() {
    yield await this.ctx.agentPresets.register(this.config)
  }
}
```

### 3.7 apps：入口，不是能力仓库

`apps/cli` 的 `runCli()` 只做命令分派；`profile` 分支把工作交给 `runProfile()`。

**Evidence** `apps/cli/src/bin.ts:26-51`

```ts
export async function runCli(options: RunCliOptions = {}): Promise<void> {
  const version = getDshRuntimeVersion()
  const { manageDesktopProfile, ...profileOptions } = options
  const invocation = parseDshArgs(process.argv.slice(2), version, manageDesktopProfile)

  switch (invocation.mode) {
    case 'exit':
      process.exitCode = invocation.exitCode
      return
    case 'profile': {
      const { runProfile } = await import('./profile-boot.ts')
      try {
        await runProfile({
          environment: loadLayeredEnv('dsh'),
          profile: invocation.profile,
          fromDefaultProfile: invocation.fromDefaultProfile,
          patchFiles: invocation.patches,
          args: invocation.args,
          ...profileOptions,
        })
```

`dsh` 发布包只声明一个 bin；产品形态由 profile 选择，而不是多个可执行文件：

**Evidence** `apps/cli/package.json:13-16`

```json
  "type": "module",
  "bin": {
    "dsh": "lib/bin.js"
  },
```

`apps/web` 是浏览器入口，不是第二个 Host：

**Evidence** `apps/web/package.json:2-5`

```json
  "name": "@deepseek-ai/dsh-web-frontend",
  "description": "Web application entry: vite build over the @deepseek-ai/dsh-client-web shell library; dist/ served by apps/cli's dsh web",
  "version": "0.2.3-alpha.4",
  "publishConfig": {
```

**Evidence** `apps/web/src/main.ts:1-3`

```ts
/** Browser entry for the Web client. */
import '@deepseek-ai/dsh-client-ui-theme/brand-font.css'
import { AppWebEntry, applyIndexInjections } from '@deepseek-ai/dsh-client-web'
```

---

## 4. 依赖方向

下面五条是我从 `package.json` 的 peer/dependency 声明和源码 import 关系里归纳出的方向规则；它们是**设计意图**，不是对整个 monorepo 做闭包扫描后的形式化证明。

### 4.1 app → composition，不反向

`runProfile()` 先 `composeProfile()`，再 `boot()`；它注入的只是 launcher facts（`profileContext`、环境快照、`PluginPackages`、`cmdlineArgs`），具体能力全部来自 patch 树。

**Evidence** `apps/cli/src/profile-boot.ts:303-351`

```ts
    const composed = await composeProfile(
      options.profile, options.patchFiles, options.fromDefaultProfile, options.resolvedProfile,
    )
```
```ts
    const ctx = await boot(NAME, rootConfig, readProfilePatches(NAME, profileContext, composed.profile), async (hostCtx) => {
      app.current = hostCtx
      hostCtx.provide('profileContext', profileContext)
      // Before any config-tree entry mounts, so plugins resolve all launch-time
      // environment values from the same immutable launch snapshot.
      hostCtx.provide(DSH_LAUNCH_ENVIRONMENT_KEY, options.environment)
      await hostCtx.plugin(PluginPackages, {
        resolution: composed.resolution,
      })
      // The command line and bounded exit request are launcher facts available
      // to every app plugin that injects the argument snapshot.
      provideCmdline(hostCtx, {
        args: options.args,
        exit: code => void shutdown.shutdown(code),
        ready: appReady.service,
      })
    })
```

### 4.2 Consumer → Service Definition，不依赖 Provider

`dsh-tool-fs` 的 peerDependencies 只有 `@deepseek-ai/dsh-fs`（契约）与 `@deepseek-ai/dsh-sandbox`，没有 `dsh-fs-local` 或 `dsh-fs-sandbox`；具体后端只在 devDependencies/组合层出现。

**Evidence** `packages/fs/tool-fs/package.json:43-50`

```json
  "peerDependencies": {
    "@deepseek-ai/dsh-attachment": "workspace:*",
    "@deepseek-ai/dsh-error": "workspace:*",
    "@deepseek-ai/dsh-fs": "workspace:*",
    "@deepseek-ai/dsh-llm": "workspace:*",
    "@deepseek-ai/dsh-sandbox": "workspace:*",
    "@deepseek-ai/dsh-sandbox-policy": "workspace:*",
```

### 4.3 Provider 可替换，Consumer 不变

`fs-sandbox` 继承 `LocalFileSystem` 并注册 `ctx.fs`；`tool-fs` 只调用 `ctx.fs`，因此换后端不改工具代码。

**Evidence** `packages/fs/fs-sandbox/src/index.ts:55-62`

```ts
export class SandboxedFileSystem extends LocalFileSystem {
  static inject = ['sandboxPolicy']

  private readonly defaultMode: SandboxMode
  constructor(ctx: Context, config: Config) {
    super(ctx, config)
    this.defaultMode = ctx.sandboxPolicy.defaultMode
  }
```

### 4.4 Agent 接口 → Agent loop 实现

`AgentFactory` 的注释明确说：consumers program against `ctx.agents` without depending on `dsh-agent-loop`；`agent-loop` 只是默认实现。

**Evidence** `packages/core/agent/src/index.ts:199-205`

```ts
/**
 * The agent-creation factory the loop implementation provides to the registry
 * via {@link AgentRegistry.setFactory}. Kept on the `dsh-agent` interface so
 * consumers (e.g. the ACP bridge) program against `ctx.agents` without
 * depending on the concrete `dsh-agent-loop` package.
 */
export interface AgentFactory {
```

`agent-loop` 的 peerDependencies 里也没有 `dsh-agent-loop` 自身；它实现 `AgentFactory` 并通过 `setFactory` 注册：

**Evidence** `packages/core/agent-loop/src/index.ts:283-285`

```ts
/** Concrete agent factory and driver service. */
export class AgentLoop extends Service implements AgentFactory {
  static inject = ['agents', 'sessions', 'llm', 'tools', 'systemPrompt', 'sessionProjections', 'sessionData']
```

### 4.5 Bundle → row packages，row 不反向依赖 bundle

一个 bundle 的 patch 行如果要解析自己的依赖，它应在自己的 `package.json` 里声明这些包；`app-boot` 会把 bundle 声明的包绑定到该 bundle 的目录。反过来，row package 不负责知道“谁把它装进哪个 profile”。

**Evidence** `packages/boot/app-boot/src/profile.ts:431-449`

```ts
  const bundlePlugins = profile === undefined ? { plugins: [], warnings: [] } : mergeBundlePlugins(profile)
  // The Promise return type is the pre-stable API; construction has no asynchronous step.
  return await Promise.resolve(new ProfileRuntimeResolution({ installAnchor, profileDir: profile?.dir, home }, {
    profilesDir,
    profileDir: profile?.dir,
    localPackageNames: Object.freeze(localPackageNames),
    linkedRoots: Object.freeze(linkedRoots.map(root => Object.freeze(root))),
    entries: Object.freeze([
      ...[...packageDirs].map(([name, packageDir]) => Object.freeze({
        name, packageDir, version: versions.get(name),
        declarer: declarers.get(name) as string, scope: 'installation' as const,
      })),
      ...[...profilePackages].map(([name, packageDir]) => Object.freeze({
        name, packageDir, version: profileVersions.get(name),
        declarer: profileDeclarers.get(name) as string, scope: 'profile' as const,
      })),
    ]),
    bundlePlugins: Object.freeze(bundlePlugins.plugins),
  }, Object.freeze(bundlePlugins.warnings)))
```

【判断】这条规则解释了为什么 DSH 的 bundle 可以是“纯 YAML”：bundle 不导出代码，它只是把“包名 → patch 文件”的声明和依赖关系交给 launcher；真正的运行时代码仍由各自的 row package 提供。

---

## 5. core vs session vs API vs host vs app

| 维度 | core | session | api | host | app |
|---|---|---|---|---|---|
| 本质 | 产品 API spine + 默认实现 | 耐久 Session 数据面 | Host 侧 Remote/BFF | HTTP/OS 宿主服务 | 进程入口/静态构建 |
| 运行位置 | Host 进程内 | Host 进程内（通常） | Host 进程内 | Host 进程内 | Node launcher / browser |
| 主要 `ctx` key | `agents`、`tools`、`systemPrompt`、`agentLoop`、`sessions` | `sessionPersistence`、`sessionProjections`、`sessionQuery` | `typertGateway`、`remote.*` | `webServer`、`directoryPicker` | 无（提供 launcher facts） |
| 是否依赖 UI | 否 | 否 | 否（只暴露协议） | 否（只提供传输） | 是（web 是 UI 构建） |
| 谁组合它 | bundle/preset | bundle | web-app / sdk | web-app | profile + bundle |
| 典型替换 | agent-loop、tool root、prompt | persistence backend | controller 集合 | webserver/frontend | 不替换（只新增 app） |

【判断】最容易混淆的是 **API 与 host**：API 关心“Client 可以调用哪些业务方法、参数/结果是什么”，host 关心“HTTP 请求如何到达、静态文件如何服务、OS 能力如何暴露”。一个只做 headless 的 profile 可以完全不要 host，但仍可有 API（例如 SDK transport）。

补充：`packages/api/gateway` 同时导出 Host 侧 `ctx.typertGateway` 与 Client 侧 `ctx.remote`；上表按“api 组主要承载 Host 侧 BFF”归类，不表示 gateway 只有 Host 半边。

**Evidence** `packages/api/gateway/src/client/index.ts:128-146`

```ts
declare module '@deepseek-ai/cordis' {
  interface Context {
    /** Generated Remote namespaces selected by the Client assembly. */
    remote: ClientRemote
  }
}

/** Required Client services: the Typert registry and the existing Connection carrier. */
export const inject = ['typert', 'connection']

/**
 * Install the typed Client Remote service.
 * @param ctx - Client Cordis root.
 */
export function apply(ctx: Context): void {
  new ClientRemoteService(ctx)
}

class ClientRemoteService extends Service implements ClientRemote {
```

**Evidence** `packages/api/gateway/src/index.ts:220-221`

```ts
export class TypertGatewayService extends Service implements TypertGateway {
  static inject = ['typert', 'remoteAccess']
```

**Evidence** `packages/host/webserver/src/index.ts:42-45`

```ts
declare module '@deepseek-ai/cordis' {
  interface Context {
    webServer: WebServer
  }
```

**Evidence** `apps/web/src/main.ts:17-37`

```ts
try {
  const el = document.getElementById('root')
  if (el === null) throw new Error('web app: missing #root')
  const entry = new AppWebEntry(el)
  if (desktop !== undefined) {
    const gate = (globalThis as { __DSH_BOOT_READY__?: PromiseWithResolvers<void> }).__DSH_BOOT_READY__
    void desktop.ready().then(async ({ injections, streamBaseUrl }) => {
      const transport = globalThis as { __DSH_TRANSPORT__?: { ownsHost: boolean; streamBaseUrl: string } }
      transport.__DSH_TRANSPORT__ = { ownsHost: true, streamBaseUrl }
      await applyIndexInjections(injections, src => new Promise<void>((resolve, reject) => {
        const script = document.createElement('script')
        script.src = src
        script.onload = () => { resolve() }
        script.onerror = () => { reject(new Error(`desktop web: failed to load ${src}`)) }
        document.head.append(script)
      }))
      gate.resolve()
    }).catch((error: unknown) => { gate.reject(error) })
  }
  void entry.run(desktop === undefined ? undefined : reportFailure)
```

---

## 6. 什么是可替换的

| 能力 | Seam / 选择点 | 出厂 Provider | 替换方式 |
|---|---|---|---|
| Agent driver | `AgentFactory` / `ctx.agents.setFactory()` | `dsh-agent-loop` | 另一个实现 `AgentFactory` 的插件 row |
| 模型调用 | `ctx.llm.registerAdapter()` | `llm-deepseek-api-key`、`llm-pi-ai` | 注册新的 adapter |
| 文件系统 | `ctx.fs` | `fs-sandbox`（base 默认）或 `fs-local` | 改 row 的 `name`/`config` |
| Shell | `ctx.shell` | `bash-sandbox` / `pwsh-sandbox`（按平台二选一） | 换 provider row |
| 进程沙箱 | `ctx.sandbox` | `sandbox-local` | 换 provider |
| Session 持久化 | `ctx.sessionPersistence` | `session-persistence-jsonl` | 换 backend row |
| Tool 执行方式 | root tool registry | `tool-registry-native`（默认）/ `tool-registry-ptc` | 改 `disabled`/`name` |
| Web 传输 | `ctx.webServer` + `frontend-static` | `host-webserver` + `host-frontend-static` | 换 host row |
| 每个 Agent 的能力集 | `agent-preset.plugins` | `standard`/`ptc`/`minimal`/`cordis` presets | 新 preset 或 patch `config.plugins` |

### 6.1 Agent driver

**Evidence** `packages/core/agent/src/index.ts:422-431`

```ts
  setFactory(factory: AgentFactory): () => void {
    const dispose = this.ctx.effect(() => {
      if (this.factory !== undefined) throw new Error('an agent factory is already registered')
      // Avoid stacking two Cordis shadow layers when a caller passes a Service
      // already read through a context. Calls are re-traced through their
      // actual owner context below.
      const target = (factory as AgentFactory & { [symbols.original]?: AgentFactory })[symbols.original] ?? factory
      this.factory = { target }
      return () => { this.factory = undefined }
    }, 'agents.setFactory()')
```

### 6.2 模型 adapter

**Evidence** `packages/llm/llm/src/index.ts:375-399`

```ts
  /**
   * Register an adapter for the given provider routes. Throws `LlmError` with code
   * `DUPLICATE_ADAPTER` if any provider already has an adapter (all-or-nothing).
   * @param providers - every provider route this adapter should serve.
   * @param adapter - the adapter that streams calls for those providers.
   * @returns the disposer, carrying {@link AdapterRegistrationHandle.replace}.
   */
  registerAdapter(providers: string[], adapter: LlmAdapter): AdapterRegistrationHandle {
    const owned = new Set<string>()
    let released = false
    const dispose = this.ctx.effect(function* (this: LlmRuntime) {
      if (providers.length === 0) throw new LlmError('an adapter must register at least one provider', 'INVALID_ADAPTER')
      this.commitRoutes(owned, this.prepareRoutes(providers, adapter, owned))
      yield () => {
        released = true
        for (const provider of owned) this.adapters.delete(provider)
        owned.clear()
        this.emitAdaptersUpdated()
      }
    }.bind(this), 'llm.registerAdapter()')
```

### 6.3 Session 持久化

**Evidence** `packages/session/session-persistence-jsonl/src/index.ts:341-347`

```ts
/**
 * JSONL Session persistence with historical-format migration.
 * Sessions materialize lazily: a created session is
 * visible to this process immediately, reaches disk on its first append or
 * flush, and never existed if the process crashes before that.
 */
export class JsonlSessionPersistence extends SessionPersistence {
```

### 6.4 Tool root：native vs PTC

base patch 同时插入两个 root，但 `tool-registry-ptc` 默认 `disabled: true`；切换只改这一行状态。

**Evidence** `packages/bundle/base/cordis.patch.yml:538-547`

```yaml
    # Shared tool definitions and the deployment’s native executor.
    - id: tools
      name: '@deepseek-ai/dsh-tools'

    - id: tool-registry-native
      name: '@deepseek-ai/dsh-tool-registry-native'

    - id: tool-registry-ptc
      name: '@deepseek-ai/dsh-tool-registry-ptc'
      disabled: true
```

### 6.5 Shell 的平台选择

base patch 用 `!!js process.platform` 让 bash 与 pwsh 两套 shell 栈互斥：

**Evidence** `packages/bundle/base/cordis.patch.yml:265-273`

```yaml
    - id: bash-sandbox
      name: '@deepseek-ai/dsh-bash-sandbox'
      disabled: !!js process.platform === 'win32'
      config:
        timeoutMs: 60000

    - id: pwsh-sandbox
      name: '@deepseek-ai/dsh-pwsh-sandbox'
      disabled: !!js process.platform !== 'win32'
```

---

## 7. 启动流程（boot flow）

### 7.1 总览

```text
dsh <profile> [app-args]
  │
  ├─ apps/cli/src/bin.ts: parseDshArgs()
  │     mode=profile → import('./profile-boot.ts').runProfile()
  │
  ├─ runProfile()
  │     1. installProxyFromEnvironment(environment snapshot)
  │     2. composeProfile(): prepareProfile() + createRuntimeResolution()
  │     3. readProfilePatches(): bundle layers → profile patch → home patch → --patch → telemetry
  │     4. boot(NAME, cordis.yml, patches, prepare)
  │
  ├─ boot()
  │     5. new Context()
  │     6. provide dshHomePath / dshPath
  │     7. ctx.plugin(Loader)
  │     8. prepare(): profileContext + launch env + PluginPackages + cmdline
  │     9. mountRootInclude(): builtins include/group + create `cordis:include`
  │    10. ctx.loader.await()
  │    11. auditStartupEntries(): required ids must activate
  │
  └─ appReady.commit(); SIGINT/SIGTERM → bounded dispose
```

### 7.2 Launcher 只解析自己的参数

launcher 拥有 `--profile`、`--patch`、dump 等 flag；第一个不认识的 token 之后全部原样交给 app。

**Evidence** `apps/cli/src/args.ts:177-184`

```ts
    .argument('[args...]', 'arguments for the booted profile\'s app (see: dsh --profile <name> --help)')
    .option('--profile <name>', 'the profile under $DSH_HOME/profiles to boot', selectProfile)
```

**Evidence** `apps/cli/src/args.ts:180`

```ts
    .option('--patch <path>', 'extra patch-list overlay applied after the profile layer (repeatable)', collect)
```

### 7.3 环境层先于任何插件

`loadLayeredEnv()` 先解析两个文件、再应用，且不覆盖已存在的进程环境变量；优先级是 inherited > invoking directory `.env` > `$DSH_HOME/.env`。

**Evidence** `packages/boot/app-boot/src/index.ts:261-281`

```ts
export function loadLayeredEnv(
  binName: string, cwd: string = process.cwd(),
  warn: (line: string) => void = line => void process.stderr.write(line),
): LaunchEnvironmentSnapshot {
  const home = resolveDshHome()
  const inherited = { ...process.env } as Record<string, string>
  const project = readEnvLayer(binName, cwd, warn, home)
  const user = home === resolve(cwd) ? undefined : readEnvLayer(binName, home, warn, home)
  for (const layer of [project, user]) {
    if (layer === undefined) continue
    for (const [name, value] of Object.entries(layer.values)) {
      if (process.env[name] === undefined) process.env[name] = value
    }
  }
  return createLaunchEnvironmentSnapshot([
    { source: 'process', values: inherited },
    ...project === undefined ? [] : [{ source: 'project-env' as const, path: project.path, values: project.values }],
    ...user === undefined ? [] : [{ source: 'user-env' as const, path: user.path, values: user.values }],
  ])
}
```

### 7.4 profile 加载：没有 package.json 就按模板初始化

`loadProfile()` 在 `$DSH_HOME/profiles/<name>` 不存在时，用 `PROFILE_TEMPLATES` 初始化；模板到 bundle 列表的映射在 `official-bundles`。

**Evidence** `packages/boot/app-boot/src/profile.ts:830-846`

```ts
export function loadProfile(
  binName: string, name: string, installAnchor: string, home: string = resolveDshHome(),
  options: { userLayer?: boolean } = {},
): Profile {
  const dir = resolveProfileDir(name, home)
  if (!existsSync(join(dir, 'package.json'))) {
    const template = PROFILE_TEMPLATES[name]
    if (template === undefined) {
      throw new Error(
        `${binName}: profile ${JSON.stringify(name)} does not exist; create it with 'dsh plugin --profile ${name} add <package>'`,
      )
    }
    initProfile(dir, template.bundles)
  }
  removeLinkProjections(dir)
  normalizeShippedProfile(name, dir, readProfileManifest(binName, dir))
  return loadProfileDirectory(binName, dir, installAnchor, options)
}
```

**Evidence** `packages/util/official-bundles/src/bundles.ts:9-26`

```ts
/** The shipped profile templates auto-initialized on first use, by name. */
export const PROFILE_TEMPLATES: Record<string, ProfileTemplate> = {
  acp: {
    bundles: ['@deepseek-ai/dsh-base', '@deepseek-ai/dsh-acp-app'],
  },
  web: {
    bundles: ['@deepseek-ai/dsh-base', '@deepseek-ai/dsh-web-app'],
  },
  headless: {
    bundles: ['@deepseek-ai/dsh-base', '@deepseek-ai/dsh-headless'],
  },
  sdk: {
    bundles: ['@deepseek-ai/dsh-base', '@deepseek-ai/dsh-sdk-app'],
  },
  'sdk-minimal': {
    bundles: ['@deepseek-ai/dsh-sdk-minimal'],
  },
}
```

### 7.5 patch 层顺序

`readProfilePatches()` 是唯一决定层序的函数：bundle 层（按 `dsh.profile.bundles` 顺序）→ profile `cordis.patch.yml` → home `$DSH_HOME/cordis.patch.yml` → `--patch` overlay（argv 顺序）→ telemetry 硬关闭 patch。

**Evidence** `packages/boot/app-boot/src/profile-context.ts:75-86`

```ts
export function readProfilePatches(binName: string, context: ProfileContext, initialProfile?: Profile): PatchOptions[] {
  const patches = structuredClone([
    ...readBundlePatches(binName, context, initialProfile),
    ...(initialProfile?.patches ?? loadOptionalPatches(binName, context.patchPath) ?? []),
    ...(loadOptionalPatches(binName, join(context.home, PROFILE_PATCH_FILENAME)) ?? []),
    ...context.overlayPaths.flatMap(path => loadOverlayPatches(binName, path)),
  ])
  const telemetryPatch = resolveTelemetryPatch(context.telemetryDisabledEnv,
    composeEntries([patches]).some(row => row.id === TELEMETRY_ROW_ID))
  if (telemetryPatch !== undefined) patches.push(telemetryPatch)
  return patches
}
```

### 7.6 运行时解析先于任何插件 import

`composeProfile()` 在 boot 前计算一次不可变的 runtime resolution；`PluginPackages` 在 `prepare()` 里安装到 Node 的 ESM/CJS 解析器，然后才允许 config tree 的 row import。

**Evidence** `apps/cli/src/profile-boot.ts:223-235`

```ts
async function composeProfile(
  name: string,
  patchFiles: readonly string[],
  fromDefaultProfile?: string,
  resolvedProfile?: ResolvedProfileRuntime,
): Promise<ComposedProfile> {
  const profile = resolvedProfile?.profile ?? prepareProfile(name, true, fromDefaultProfile)
  if (resolvedProfile !== undefined) writeFileSync(join(profile.dir, PROFILE_ROOT_FILENAME), PROFILE_ROOT_CONFIG)
  const resolutionOptions = { installAnchor: resolvedProfile?.installAnchor ?? INSTALL_ANCHOR, profile }
  const resolution = await createRuntimeResolution(resolutionOptions)
  reportBundlePluginWarnings(NAME, resolution)
  return { profile, resolution, overlayPaths: patchFiles.map(file => resolve(file)) }
}
```

**Evidence** `packages/boot/app-boot/src/profile-resolution/service.ts:60-71`

```ts
export class PluginPackages extends Service {
```
```ts
    super(ctx, 'pluginPackages')
    if (config.resolution === undefined) return
    this.current = config.resolution
    const interception = installRuntimeInterception(config.resolution)
    this.disposeWorkerResolution = registerWorkerResolution(config.resolution)
```

### 7.7 `boot()` 的精确顺序

`boot()` 先建根 Context，提供 `dshHomePath`/`dshPath`，再挂 Loader；`prepare` 在所有 config-tree entry mount 之前运行；之后才 `mountRootInclude()`。

**Evidence** `packages/boot/app-boot/src/index.ts:1360-1390`

```ts
  const ctx = new Context()
```
```ts
  let stage = 'host preparation failed'
  try {
    ctx.baseUrl = pathToFileURL(dirname(absoluteConfigPath)).href + '/'
    ctx.provide('dshHomePath', dshHomePath)
    ctx.provide('dshPath', dshPath)
    await ctx.plugin(Loader)
    await prepare?.(ctx)
    stage = 'plugin tree failed to load'
    await mountRootInclude(ctx, absoluteConfigPath, patches, bareModuleBaseUrl, binName)
    await ctx.get('loader')?.await()
    if (ctx.get('loader') === undefined) return ctx
    await auditStartupEntries(ctx, binName)
    return ctx
```

### 7.8 根 Include 是 `cordis:include`，不是普通 YAML 行

`mountRootInclude()` 注册两个 Loader builtin：`cordis:include` 和 `cordis:group`；根 entry 的 id 固定为 `include`，这样启动诊断和快照稳定。

**Evidence** `packages/boot/app-boot/src/index.ts:769-803`

```ts
  ctx.loader.builtins.include = bareModuleBaseUrl === undefined
    ? Include
    : class HostResolvedRootInclude extends Include {
```
```ts
  ctx.loader.builtins.group = Group
  // Pinned id: the bootstrap include is app glue, not a config row, and its
  // id appears in Loader failure chains — a random id would make startup
  // diagnostics unstable across runs (and snapshot fixtures).
  // The launcher's own copy is prepared here: compatibility decisions must be made before the root
  // Include imports anything, and they change no profile patch layer, manifest, or bundle list.
  const prepared = prepareProfilePatches(ctx, [...patches], pathToFileURL(dirname(absoluteConfigPath)).href + '/', binName)
  const includeConfig: Include.Config = {
    path: pathToFileURL(absoluteConfigPath).href,
    ...prepared.length > 0 ? { patches: prepared } : {},
  }
  const rootInclude: EntryOptions = {
    id: 'include',
    name: 'cordis:include',
    config: includeConfig,
  }
  const includeId = await ctx.loader.create(rootInclude)
```

【判断】根 `cordis.yml` 实际上是一个空数组；`prepareProfile()` 每次启动都会把它重写成空数组，防止 Loader 的 tree write-back 把组合后的行烘焙进文件，导致下次启动重复插入 bundle 行。

**Evidence** `apps/cli/src/profile-boot.ts:178-198`

```ts
/**
 * Load a resolved profile for `name` and (re)write the empty root config. The
 * root is always rewritten: the whole composition is patch layers, and the
 * vendored Loader's tree write-back (a plugin self-disposing persists the
 * current tree) can bake composed rows into this file — which would duplicate
 * every bundle insert on the next boot. The file exists on disk only because
 * the Loader needs a real include root to anchor `baseUrl` at the profile
 * directory (the config dump anchors on the same file, so both compose over
 * the identical base).
```

### 7.9 启动完成条件与失败处理

`auditStartupEntries()` 只强制一组全局 required ids；缺失或显式 disabled 的 required id 不报错，但 enabled 却无法激活的 required entry 会让整个启动失败并 dispose 已挂载的树。

**Evidence** `packages/boot/app-boot/src/index.ts:1053-1064`

```ts
const requiredStartupEntryIds = new Set<string>([
  'agent-loop',
  'tool-registry-native',
  'tool-registry-ptc',
  'webserver',
  'web-runtime',
  'modules',
  'connection',
  'headless-runner',
  'acp',
  'sdk-jsonrpc-server',
])
```

**Evidence** `packages/boot/app-boot/src/index.ts:1305-1319`

```ts
export async function auditStartupEntries(
  ctx: Context,
  binName: string,
  warn: (line: string) => void = line => void process.stderr.write(line),
): Promise<void> {
  const failures = await inactiveEntries(ctx)
  const required = new Set(failures.filter(failure => (failure.entry !== undefined && failure.entry === bootstrapIncludes.get(ctx))
    || requiredStartupEntryIds.has(failure.id)))
  if (required.size > 0) {
    throw new StartupError(startupDiagnostic(binName, failures, required), failures.map(failure => ({
      id: failure.id, module: failure.name, required: required.has(failure),
      fiberState: failure.entry?.fiber?.state, outcome: failure.outcome,
    })))
  }
  if (failures.length > 0) warn(activationDiagnostic(binName, failures))
}
```

进程级兜底是 `installFailLoud`：未处理的 rejection 或未捕获异常都写成一条带 label 的 stderr 诊断，然后 `exit(1)`；release hook 最多等 2 秒，避免终端卡在 raw mode。

**Evidence** `packages/boot/app-boot/src/index.ts:1022-1034`

```ts
  const onRejection = (err: unknown): void => {
    if (assembledActivationRejections.has(err)) return
    // Label kept stable: the Web profile expected-output e2e tests match it.
    report(err, 'fatal load failure')
  }
  const onException = (err: unknown): void => { report(err, 'fatal uncaught exception') }
  const uninstall = (): void => {
    proc.off('unhandledRejection', onRejection)
    proc.off('uncaughtException', onException)
  }
  proc.on('unhandledRejection', onRejection)
  proc.on('uncaughtException', onException)
  return uninstall
```

信号处理与正常退出走同一个 bounded shutdown：默认 5 秒 grace，然后强制 exit。

**Evidence** `apps/cli/src/process-shutdown.ts:52-63`

```ts
  const start = (code: number, forceAfterDispose: boolean): Promise<void> => {
    if (pending !== undefined) return pending
    timeout = setTimeout(() => { forceExitOnce(code) }, timeoutMs)
    pending = Promise.resolve().then(dispose).then(
      () => {
        if (forceAfterDispose) forceExitOnce(code)
        else completeOnce(code)
      },
      () => { forceExitOnce(code) },
    )
    return pending
  }
```

---

## 8. 新能力挂在哪里

| 目标 | 挂载点 | 需要改的 composition |
|---|---|---|
| 新增模型 provider | `ctx.llm.registerAdapter(providers, adapter)` | 在 `llm` 行之后插入 provider row |
| 新增模型可见工具 | `ctx.tools.register(defineTool(...))` | 插入 tool row；可选 preset 行 |
| 新增一个外部能力（如新数据库/新远程执行） | 定义 `Service` 子类 + `super(ctx, 'name')`；Provider 注册；Consumer `inject` 该名字 | 在 bundle patch 插入 provider row |
| 给不同 Agent 不同工具/提示词 | `agent-preset.config.plugins` | 新增 preset 文件或 patch `config.plugins` |
| 新增耐久事实 | `SessionEventMap` 增类型 + `ctx.sessionProjections.register()` | 新增 event + projection row |
| 新增 Host HTTP 端点 | `ctx.webServer.register()` 或 Typert `@Remote` 控制器 | 在 web-app/其他 surface bundle 插 row |
| 新增浏览器 UI | 新增 `dsh.client` 行，`modules` 扫描成 `window.__DSH_BOOT__` | 在 `web-app` patch 插入 client row |

### 8.1 工具注册

`ctx.tools.register()` 返回精确的 disposer；tool 的 `guidance` 和 tool 本体在同一个 effect 里注册/卸载。

**Evidence** `packages/core/tools/src/index.ts:168-198`

```ts
  register(tool: ToolDefinition): () => void {
    assertToolDefinition(tool)
    const guidance = tool.guidance
    if (guidance === undefined) {
      return this.layers.effect(this.ctx, layer => layer.tools.insert(tool.name, tool), { label: 'tools.register()' })
    }
    const section = guidance.section ?? `tool:${tool.name}`
    return this.ctx.effect(function* (this: ToolsService) {
      yield this.layers.effect(this.ctx, layer => layer.tools.insert(tool.name, tool), { label: 'tools.register()' })
      yield this.ctx.systemPrompt.section({
        name: section,
        order: this.ctx.systemPrompt.getSectionOrder(guidance.order),
        interpolate: false,
        ...guidance.retirement === undefined ? {} : { retirement: guidance.retirement },
      })
    }.bind(this), 'tools.register()')
  }
```

### 8.2 新 Service 的形态

最小形态是继承 `Service` 并在构造函数里 `super(ctx, '<name>')`；这会把实例注册到当前 fiber，fiber dispose 时自动撤销。

**Evidence** `vendor/cordis/src/service.ts:45-61`

```ts
  constructor(protected ctx: Context, name: string) {
    name ??= this.constructor['provide'] as string

    let self = this
    const tracker: Tracker = {
      associate: name,
      property: 'ctx',
    }
    if (self[symbols.invoke]) {
      self = createCallable(name, joinPrototype(Object.getPrototypeOf(this), Function.prototype), tracker)
    }
    self.ctx = ctx
    self.name = name
    defineProperty(self, symbols.tracker, tracker)

    self.ctx.reflect.provide(name, self, this[symbols.check])
    return self
  }
```

### 8.3 每个 Agent 的能力组合

preset 的 `plugins` 是普通的 `EntryOptions[]`；registry 在独立 scope 中挂载并审计。

**Evidence** `packages/preset/agent-preset-registry/src/mount.ts:204-216`

```ts
export async function mountPreset(ctx: Context, id: string, plugins: PresetDefinition['plugins']): Promise<PresetMount> {
  if (scopeOf(ctx) === undefined) throw new Error('agent-preset: mounting requires a scope')
  await ctx.fiber.await()
  const tree = new PresetTree(ctx)
  ctx.effect(() => () =>{  tree.root.stop() }, 'agent-preset.tree')
  await tree.root.update(prepareProfileEntries(ctx, plugins as EntryOptions[], ctx.baseUrl))
  const audit = await auditRows(tree)
  const leaked = leakedServices(ctx, ctx.fiber)
  if (audit.failed.length > 0) throw new Error(audit.failed.join('\n'))
  if (leaked.length > 0) throw new Error(`Preset services require isolate realms: ${leaked.join(', ')}`)
  const mount = { presetId: id, fiber: ctx.fiber, tree, key: scopeOf(ctx) }
  return mount
}
```

### 8.4 耐久事实

新增 model-visible 事实必须扩展 `SessionEventMap`；projection 只是从已提交事件 fold 出来的派生视图，不是事实源。

**Evidence** `packages/core/session/src/types.ts:274`

```ts
export interface SessionEventMap {
```

**Evidence** `packages/session/session-projection/src/index.ts:332-336`

```ts
  register<K extends keyof SessionProjectionMap, S>(
    definition: Omit<ProjectionDefinition<K, S>, 'wire'> & {
      wire: NonNullable<ProjectionDefinition<K, S>['wire']>
    },
  ): Promise<ProjectionHandle<S>>
```

---

## 9. 本页没有覆盖的边界

- **desktop**：`apps/desktop`/`apps/desktop-host` 不在本页深读范围；只在“app 通过 profile 组合”这一层提及。
- **完整依赖图**：第 4 节的方向规则基于 peerDependencies 与代表性源码，并非 `docs/module-graph.md` 的全量闭包验证。
- **runtime resolution 细节**：本页只把它当作 boot 阶段的一个服务边界；profile-local bundle/package 的 Node resolver 拦截细节留给 02 与后续 boot 专题。
- **UI 细节**：`packages/client` 只说明它是浏览器半边；不分析具体 `ui-*` 组件。

---

## 10. 本页读过的文件

- `packages/README.md`
- `packages/core/README.md`
- `packages/core/agent/README.md`
- `packages/core/agent/src/index.ts`
- `packages/core/agent-default-model/README.md`
- `packages/core/agent-default-model/src/index.ts`
- `packages/core/agent-tool-presentation/README.md`
- `packages/core/session-data/README.md`
- `packages/core/session-data/src/index.ts`
- `packages/core/agent-loop/README.md`
- `packages/core/agent-loop/src/index.ts`
- `packages/core/agent-loop/package.json`
- `packages/core/agent/package.json`
- `packages/core/session/README.md`
- `packages/core/session/src/types.ts`
- `packages/core/session-store/README.md`
- `packages/core/session-store/src/index.ts`
- `packages/core/tools/README.md`
- `packages/core/tools/src/index.ts`
- `packages/core/tools/package.json`
- `packages/core/system-prompt/README.md`
- `packages/core/system-prompt/src/index.ts`
- `packages/core/scope/README.md`
- `packages/core/tool-registry-native/README.md`
- `packages/core/tool-registry-ptc/README.md`
- `packages/session/README.md`
- `packages/session/session-persistence/src/index.ts`
- `packages/session/session-persistence-jsonl/src/index.ts`
- `packages/session/session-projection/src/index.ts`
- `packages/session/session-data-persisted/src/index.ts`
- `packages/api/README.md`
- `packages/api/gateway/README.md`
- `packages/api/gateway/src/index.ts`
- `packages/api/gateway/src/client/index.ts`
- `packages/host/README.md`
- `packages/host/webserver/src/index.ts`
- `packages/host/frontend-static/README.md`
- `packages/host/plugin-inventory/README.md`
- `packages/host/plugin-inventory/src/index.ts`
- `packages/client/README.md`
- `packages/llm/llm/README.md`
- `packages/llm/llm/src/index.ts`
- `packages/llm/llm-deepseek/README.md`
- `packages/fs/fs/README.md`
- `packages/fs/fs/src/index.ts`
- `packages/fs/fs-local/README.md`
- `packages/fs/fs-local/src/index.ts`
- `packages/fs/fs-sandbox/README.md`
- `packages/fs/fs-sandbox/src/index.ts`
- `packages/fs/tool-fs/package.json`
- `packages/sandbox/sandbox/src/index.ts`
- `packages/sandbox/sandbox-local/src/index.ts`
- `packages/sandbox/sandbox-policy/src/index.ts`
- `packages/shell/shell/src/index.ts`
- `packages/shell/bash-local/src/index.ts`
- `packages/shell/README.md`
- `packages/preset/README.md`
- `packages/preset/agent-preset/src/index.ts`
- `packages/preset/agent-preset-registry/README.md`
- `packages/preset/agent-preset-registry/src/index.ts`
- `packages/preset/agent-preset-registry/src/mount.ts`
- `packages/preset/persona/README.md`
- `packages/preset/persona/src/index.ts`
- `packages/bundle/README.md`
- `packages/bundle/base/README.md`
- `packages/bundle/base/src/index.ts`
- `packages/bundle/base/package.json`
- `packages/bundle/base/cordis.patch.yml`
- `packages/bundle/web-app/package.json`
- `packages/bundle/web-app/cordis.patch.yml`
- `packages/bundle/web-app/src/index.ts`
- `packages/bundle/web-app/presets/standard.patch.yml`
- `packages/bundle/sdk-minimal/README.md`
- `packages/bundle/headless/README.md`
- `packages/boot/README.md`
- `packages/boot/app-boot/README.md`
- `packages/boot/app-boot/src/index.ts`
- `packages/boot/app-boot/src/profile.ts`
- `packages/boot/app-boot/src/profile-context.ts`
- `packages/boot/app-boot/src/profile-resolution/service.ts`
- `packages/boot/app-boot/src/profile-resolution/resolver.ts`
- `packages/boot/app-boot/src/compatibility-preflight.ts`
- `packages/boot/app-boot/src/bundle-platform.ts`
- `packages/boot/app-boot/src/profile-plugins.ts`
- `packages/boot/app-boot/src/startup-diagnostics.ts`
- `packages/boot/app-boot/src/plugin-compatibility.ts`
- `packages/boot/app-boot/src/profile-compatibility.ts`
- `packages/boot/app-boot/src/package-meta.ts`
- `packages/boot/app-boot/src/include-filename.ts`
- `packages/boot/app-boot/src/profile-sanitize.ts`
- `packages/boot/app-boot/src/config-schema/index.ts`
- `packages/boot/app-boot/src/config-schema/types.ts`
- `packages/boot/cmdline/README.md`
- `packages/boot/cmdline/src/index.ts`
- `packages/boot/hmr/README.md`
- `packages/boot/hmr/src/index.ts`
- `packages/boot/plugin-manager/README.md`
- `packages/boot/plugin-manager/src/index.ts`
- `packages/boot/config-editor/README.md`
- `packages/boot/config-editor/src/index.ts`
- `packages/boot/remote-config/README.md`
- `packages/boot/plugin-market/README.md`
- `packages/util/official-bundles/src/bundles.ts`
- `apps/cli/README.md`
- `apps/cli/src/bin.ts`
- `apps/cli/src/args.ts`
- `apps/cli/src/profile-boot.ts`
- `apps/cli/src/process-shutdown.ts`
- `apps/cli/package.json`
- `apps/web/package.json`
- `apps/web/src/main.ts`
- `vendor/cordis/README.md`
- `vendor/cordis/package.json`
- `vendor/cordis/src/context.ts`
- `vendor/cordis/src/registry.ts`
- `vendor/cordis/src/service.ts`
- `vendor/cordis/src/fiber.ts`
- `vendor/cordis/src/events.ts`
- `vendor/cordis/src/utils.ts`
- `vendor/loader/src/index.ts`
- `vendor/loader/src/config/entry.ts`
- `vendor/loader/src/config/tree.ts`
- `vendor/loader/src/config/isolate.ts`
- `vendor/include/src/patch.ts`
- `docs/architecture.md`
- `docs/cordis-primer.md`

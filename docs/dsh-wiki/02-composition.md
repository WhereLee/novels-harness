# 02 · 组合模型：Cordis、插件行、Profile/Bundle/Patch 与作用域

> 本页回答：DSH 的“组合”到底组合什么？Cordis 的 Context/Service/Fiber 是什么关系？YAML 里的一行 row 如何变成一个运行中的插件？profile、bundle、patch 三者的职责和优先级是什么？`scope` 与 `isolate` 有什么区别？插件卸载、HMR 重载和进程退出时会发生什么？
>
> 配套页：[01-system-map.md](01-system-map.md) 给出分层、包归属与启动流程。本页只解释机制，不重复包地图。
>
> 证据约定同 01：路径相对 `C:\Users\lrs\Desktop\btxt\dsh-src`，commit `da0d9842537f4ce472691d53ad9467eaa5a0b0a8`。`【判断】` 表示我的解释，不是源码直接陈述。

---

## 1. 先建立三个直觉

1. **Cordis 是“服务容器 + 生命周期”框架**，不是 MVC，也不是依赖注入容器那么简单：它把每个插件的注册、事件监听、服务提供都绑定到一条 Fiber 上，Fiber 卸载时统一反向清理。
2. **DSH 的“配置”不是配置对象，而是 entry list**。每个 YAML 行是一个 `EntryOptions`，Loader 按 `name` 导入模块，按 `config` 创建插件实例。
3. **Profile/Bundle/Patch 是“如何生成 entry list”的机制**，不是运行时框架的一部分；它们最终都归约为“对空数组应用一组 patch”。

【判断】把这三层分开，是理解 DSH 的关键：Cordis 负责“怎么跑”，Loader/entry list 负责“跑哪些”，profile/bundle/patch 负责“谁决定跑哪些”。

---

## 2. Cordis 运行模型

### 2.1 Context：服务容器 + 作用域链

`Context` 是一个代理对象。普通属性读取走 service resolver；`extend()`、`isolate()`、`intercept()` 创建子 context，不修改父 context。

**Evidence** `vendor/cordis/src/context.ts:42-52`

```ts
export class Context {
  /** Symbol key of the root context: `ctx[Context.root]` is the application's root context, shared by every child context. */
  static readonly root: unique symbol = symbols.root
  /** Symbol key under which a disposer exposes its {@link EffectMeta} diagnostics tree. */
  static readonly effect: unique symbol = symbols.effect
  /** Symbol key for a context's listener filter, consulted on every event dispatch. */
  static readonly filter: unique symbol = symbols.filter
  /** Symbol key of the isolation map: `ctx[Context.isolate]` maps each service name to its scope label. */
  static readonly isolate: unique symbol = symbols.isolate
  /** Symbol key of the intercept map: `ctx[Context.intercept]` maps each service name to its intercept metadata. */
  static readonly intercept: unique symbol = symbols.intercept
```

根 `Context` 的构造函数安装四个内建服务：`reflect`、`registry`、`events`、`logger`，并把自身包成 Proxy 返回。

**Evidence** `vendor/cordis/src/context.ts:72-86`

```ts
  /** Create the root context and install the built-in services. */
  constructor() {
    this[symbols.isolate] = Object.create(null)
    this[symbols.intercept] = Object.create(null)
    const self = new Proxy<this>(this, ReflectService.handler)
    this[symbols.root] = self
    this.baseUrl = undefined
    this.fiber = new Fiber(self, {}, Object.create(null), null, () => [])
    this.reflect = new ReflectService(self)
    this.registry = new RegistryService(self)
    this.events = new EventsService(self)
    this.logger = new LoggerService(self)
    this.fiber._disposables.clear()
    return self
  }
```

【判断】因此 `ctx` 不是“全局单例”：每个插件拿到的是父 context 的 `extend()` 子 context（Fiber 创建时做），注册和读取都沿原型链解析。`ctx.foo` 与 `ctx.get('foo')` 的差异，来自 resolver 是否要求当前 fiber 的 `inject` 声明；后者可以读全局 store，前者受 topology 约束。

### 2.2 Service：一个带名字的能力

`Service` 子类在构造函数里调用 `super(ctx, name)`，立即把实例注册到当前 context；注册是当前 fiber 的 effect，fiber 卸载时自动撤销。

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

**Evidence** `vendor/cordis/src/reflect.ts:46`

```ts
  provide(name: string, value?: any): () => void
```

【判断】Service 是 DSH 里“能力”的最小单位。一个包可以只导出 Service Definition（抽象类/接口），另一个包导出 Provider（继承并 `super(ctx, 'name')`），第三个包作为 Consumer 只 `inject: ['name']`。这三者可以在不同包里，也可以合并，但角色不应混淆。

### 2.3 Plugin 与 Fiber：一次加载就是一个实例

Cordis 接受三种插件形态：函数、类、带 `apply` 的对象；它们可以带 `inject`、`Config`、`provide`、`intercept` 元数据。

**Evidence** `vendor/cordis/src/registry.ts:91-133`

```ts
/** Supported plugin entrypoint shapes. */
export type Plugin<T = any> =
  | Plugin.Function<T>
  | Plugin.Constructor<T>
  | Plugin.Object<T>
```
```ts
export namespace Plugin {
  /** Shared metadata understood by the plugin registry and related tooling. */
  export interface Base<T = any> {
    /** Display name used for fiber diagnostics and logger names. */
    name?: string
    /** Standard-schema validator applied to config before the plugin starts. */
    Config?: StandardSchemaV1<any, T>
    /** Services the plugin requires; it only loads while all are available. */
    inject?: Inject
    /** Service name(s) the plugin provides (read by `Service` and by loaders). */
    provide?: string | string[]
    /** Service names whose intercept config the plugin declares it consumes. */
    intercept?: Dict<boolean>
  }
```

`ctx.plugin()` 解析插件形态、复用/创建 runtime 记录，然后创建一条新的 Fiber。

**Evidence** `vendor/cordis/src/registry.ts:316-335`

```ts
  plugin(plugin: Plugin, config?: any, getOuterStack = buildOuterStack()) {
    // check if it's a valid plugin
    const callback = this.resolve(plugin)
    if (!callback) throw new Error('invalid plugin, expect function or object with an "apply" method, received ' + typeof plugin)
    this.ctx.fiber.assertActive()

    let runtime = this._internal.get(callback)
    if (!runtime) {
      let name = plugin.name
      if (name === 'apply') name = undefined
      runtime = { name, callback, fibers: new DisposableList(), Config: plugin.Config }
      this._internal.set(callback, runtime)
    }

    const fiber = new Fiber(this.ctx, config, Inject.resolve(plugin.inject), runtime, getOuterStack)
    const wrapped = Object.create(fiber) as Fiber & PromiseLike<Fiber>
    wrapped.then = (onFulfilled, onRejected) => {
      return fiber.await().then(onFulfilled, onRejected)
    }
    return wrapped
  }
```

Fiber 的状态机是：`PENDING`（等 service）→ `LOADING` → `ACTIVE`；失败是 `FAILED`；卸载是 `UNLOADING` → `DISPOSED`。

**Evidence** `vendor/cordis/src/fiber.ts:169-184`

```ts
/**
 * Lifecycle state for one plugin fiber.
 *
 * `PENDING` — waiting for required services; `LOADING` — the plugin callback
 * is running; `ACTIVE` — loaded and providing; `FAILED` — the callback or its
 * config threw; `UNLOADING` — disposers are running; `DISPOSED` — the fiber
 * was removed and cannot restart.
 */
export const enum FiberState {
  PENDING,
  LOADING,
  ACTIVE,
  FAILED,
  DISPOSED,
  UNLOADING,
}
```

### 2.4 inject 决定加载顺序，而不是 YAML 行序

Fiber 创建后，只要不在卸载中，就会对 `inject` 里的每个名字做一次 `_checkImpl()`，然后 `_refresh()`；服务可用则激活，不可用则保持 `PENDING`。

**Evidence** `vendor/cordis/src/fiber.ts:338-347`

```ts
      // Keep the initial notification's historical PENDING view. The loader
      // may also extend `inject` in that notification, so resolve dependencies
      // only after publication. A reentrant parent unload makes the child
      // disposer responsible for draining any PENDING effects instead.
      if (this.uid !== null && parent.fiber.state !== FiberState.UNLOADING) {
        for (const name of Object.keys(this.inject)) {
          this._checkImpl(name)
        }
        this._refresh()
      }
```

`_getState()` 直接由 `_error`、`epoch`、`uid` 推导 `FAILED`/`ACTIVE`/`PENDING`/`DISPOSED`。

**Evidence** `vendor/cordis/src/fiber.ts:602-607`

```ts
  private _getState() {
    if (this.uid === null) return FiberState.DISPOSED
    if (this._error) return FiberState.FAILED
    if (this._runner.epoch !== INACTIVE) return FiberState.ACTIVE
    return FiberState.PENDING
  }
```

【判断】所以 DSH 的 bundle patch 行**不需要按依赖顺序排列**。一个 row 只要声明了 `inject`，就会等到 provider 出现；行序主要影响读者理解和 patch 覆盖顺序，不影响激活顺序。base patch 的注释也明确说 “Row order carries no load semantics (activation is service-availability driven)”。

**Evidence** `packages/bundle/base/cordis.patch.yml:12-13`

```yaml
# Row order carries no load semantics (activation is service-availability
# driven); the grouping is for readers.
```

### 2.5 effect：注册即可逆

`ctx.effect(execute, label)` 立即执行 `execute`，收集它返回的 disposer；disposer 在 fiber 卸载或显式调用时运行。同步 effect 的多个 disposer 按**注册顺序的逆序**执行；异步 effect 会串行等待。

**Evidence** `vendor/cordis/src/fiber.ts:430-447`

```ts
  /**
   * Register a cleanup-aware effect on this fiber.
   *
   * `execute` runs immediately; the disposers it produces are collected and
   * run (in reverse order) either when the returned disposer is called or
   * when the fiber unloads, whichever comes first. Calling the disposer twice
   * is a no-op. Throws `CordisError('INACTIVE_EFFECT')` if the fiber is
   * already disposed, and `TypeError` if `execute` returns an invalid shape.
   *
   * @param execute — the effect body; see {@link Effect} for accepted shapes.
   * @param label — effect label shown in `getEffects()` diagnostics.
   * @returns a disposer that tears the effect down and settles once done.
   */
  effect(execute: () => SyncEffect, label?: string): Disposable<Promise<void>>
```

**Evidence** `vendor/cordis/src/fiber.ts:455-469`

```ts
    const dispose = () => {
      if (disposing) return disposalTask
      disposing = true
      let task!: void | Promise<void>
      for (const disposable of disposables.splice(0).reverse()) {
        if (task) {
          task = task.then(() => runDisposable(disposable))
        } else {
          const result = runDisposable(disposable)
          if (isObject(result) && 'then' in result) {
            task = result as any
          }
        }
      }
      return disposalTask = task
```

【判断】“注册即可逆”是 DSH 能做 HMR、plugin toggle、preset revision 和干净退出的基础：工具、prompt section、event listener、service 都通过 effect 注册，因此不需要每个子系统手写 `unregister` 逻辑。

### 2.6 event：五种分发模式

Cordis 的事件不是 DOM 事件；它有 `emit`、`parallel`、`serial`、`bail`、`waterfall` 五种分发语义。`waterfall` 是 around-middleware，必须调用 `next()` 才继续。

**Evidence** `vendor/cordis/src/events.ts:29-37`

```ts
/**
 * Event dispatch strategy used by the event service.
 *
 * `emit` runs synchronous listeners without awaiting them, `parallel` awaits
 * all listeners together, `serial` awaits them in order until one bails,
 * `bail` stops on the first synchronous bail value, and `waterfall` composes
 * listeners around a final `next` callback.
 */
export type DispatchMode = 'emit' | 'parallel' | 'serial' | 'bail' | 'waterfall'
```

DSH 的扩展点大量使用 event：`agent/pre-step` 是 waterfall，`tools/pre-execute` 是 waterfall，`session/event` 是 emit。事件监听同样挂在 fiber 上，fiber dispose 时自动移除。

---

## 3. 插件行（plugin row）

### 3.1 一行到底是什么

Loader 的 `EntryOptions` 只有六个核心字段：`id`、`name`、`config`、`group`、`disabled`、`inject`。

**Evidence** `vendor/loader/src/config/entry.ts:9-23`

```ts
/** Serialized plugin entry options stored in loader config files. */
export interface EntryOptions {
  /** Stable id inside the containing entry tree. */
  id: string
  /** Module specifier imported by the entry tree. */
  name: string
  /** Config passed to the plugin. */
  config?: any
  /** Marks this entry as a nested group. */
  group?: boolean | null
  /** Prevents this entry and descendants from running. */
  disabled?: boolean | null
  /** Required services or service intercept config for this entry. */
  inject?: Inject | null
}
```

`id` 是 patch 的寻址键：同一个 entry tree 内必须唯一；`name` 是模块 specifier，可以是包名、绝对路径、file URL，或 `cordis:include`/`cordis:group` 这样的 builtin。

### 3.2 从 row 到 Fiber

Loader 的 `Entry._init()` 做四件事：按 `name` import、unwrap exports、刷新 context、`ctx.registry.plugin()`。

**Evidence** `vendor/loader/src/config/entry.ts:263-276`

```ts
  private async _init() {
    let moduleNamespace: unknown
    try {
      moduleNamespace = await this.parent.tree.import(this.options.name, this.getOuterStack)
    } catch (error) {
      this._reportImport(error)
      return
    }
    const plugin = this.loader.unwrapExports(moduleNamespace)
    await this._patchContext([])
    this.loader.showLog(this, 'apply')
    this.fiber = this.ctx.registry.plugin(plugin, this.options.config, this.getOuterStack)
    this.moduleNamespace = moduleNamespace
  }
```

【判断】这意味着 row 的 `name` 不是“文件路径”语义，而是“ESM import specifier”语义；解析遵循 Node 的 exports/conditions，并由 launcher 的 runtime resolution 兜底。`config` 原样传给插件构造函数/apply。

### 3.3 group row：嵌套 entry list

一个 `group: true` 的行不是一个可执行插件，而是一组子行；它的 `config` 是 `EntryOptions[]`。group 本身永远 enabled，`disabled` 只作用于子行。

**Evidence** `vendor/loader/src/config/entry.ts:92-102`

```ts
  /** True when this entry or any owning parent entry is disabled. */
  get disabled() {
    // group is always enabled
    if (this.options.group) return false
    let entry: Entry | undefined = this
    do {
      if (this._resolveDisabled(entry.options)) return true
      entry = entry.parent.ctx.fiber.entry
    } while (entry)
    return false
  }
```

### 3.4 `disabled` 与 `!!js`

`disabled` 可以是布尔值，也可以是 `!!js` 表达式。表达式在每次 mount 决策时对 Loader context 求值；原始表达式保留在 options 里，因此写回配置不会丢形式。

**Evidence** `vendor/loader/src/config/entry.ts:104-112`

```ts
  /**
   * Effective disabled state: a `!!js` expression evaluates against the loader
   * context. The raw node stays in the options, so write-back keeps the form.
   */
  private _resolveDisabled(options: EntryOptions): boolean {
    return isJsExpr(options.disabled)
      ? Boolean(this.evaluate(options.disabled.__jsExpr))
      : Boolean(options.disabled)
  }
```

`config` 里的 `!!js` 则在插件的依赖可用之后、配置校验之前求值；这样 `config: { port: !!js ctx.webStartup.port ?? 3080 }` 才能读到 app 自己发布的服务。

**Evidence** `vendor/loader/src/index.ts:122-130`

```ts
    // Registered after the built-in validation listener, so interpolation runs
    // on the source config and validation sees the interpolated result.
    ctx.on('internal/config', (fiber, next) => {
      const config = next()
      if (!fiber.entry || fiber.parent.fiber?.entry === fiber.entry) return config
      sources.set(fiber, config)
      // Tree carriers preserve the expressions owned by their child entries.
      if (fiber.runtime?.callback[EntryGroup.key]) return config
      return interpolate(fiber.ctx, config)
```

【判断】`!!js` 不是“配置模板语言”，而是**在插件 context 中执行受信 JS**。它让 row 能读取其他服务、平台、环境变量，但也意味着 profile 配置和插件代码一样是受信代码；DSH 不把 preset/profile 当安全沙箱。

### 3.5 一个真实 row 的展开

base 的 `session-query-sqlite` 行展示了一个典型 row：稳定 id、包名、完整 config。

**Evidence** `packages/bundle/base/cordis.patch.yml:166-170`

```yaml
    - id: session-query-sqlite
      name: '@deepseek-ai/dsh-session-query-sqlite'
      config:
        path: ':memory:'
        openAt: never
```

web-app 的 `webserver` 行展示了 `inject` + `!!js` + fallback 的组合：`webStartup` 服务先由 `web-startup` 行提供，`webserver` 行再读取它。

**Evidence** `packages/bundle/web-app/cordis.patch.yml:202-211`

```yaml
    - id: webserver
      name: '@deepseek-ai/dsh-host-webserver'
      inject: [webStartup]
      config:
        host: !!js ctx.webStartup.host ?? '127.0.0.1'
        port: !!js ctx.webStartup.port ?? 3080
        tls: !!js ctx.webStartup.tls
        compression: gzip
        compressionLevel: 1
        compressionThresholdBytes: 1024
```

---

## 4. Profile / Bundle / Patch

### 4.1 Profile：一个命名组合目录

Profile 位于 `$DSH_HOME/profiles/<name>`，包含：

- `package.json`：`dsh.profile.bundles` 有序 bundle 列表 + 外部插件依赖；
- `cordis.patch.yml`：用户自己的 patch 层；
- `compatibility.json`：精确版本豁免（可选）；
- `node_modules`：profile 自己安装的插件。

**Evidence** `packages/boot/app-boot/src/profile.ts:5-14`

```ts
 * A profile is a directory under `$DSH_HOME/profiles/<name>` holding a
 * `package.json` (out-of-tree plugin dependencies plus the profile manifest
 * `dsh.profile` with its ordered `bundles` list) and a `cordis.patch.yml`
 * (the user's own patch layer, applied after every bundle layer). Bundles are
 * npm packages whose manifest declares
 * `"dsh": { "bundle": { "patch": "./cordis.patch.yml" } }` (one file, or an
 * ordered list of files); the tree is composed by applying each bundle's patch
 * lists in `dsh.profile.bundles` order over an empty entry list, then the
 * profile's own patches, then any launcher layers (`--patch` files and
 * flag-derived patches).
```

`loadProfile()` 在目录不存在时按 shipped template 初始化，然后读取 bundle 层和用户层。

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

### 4.2 Bundle：可安装的 patch 层

Bundle 是 npm 包，声明 `dsh.bundle.patch`；它可以是一个文件，也可以是有序的多个文件。`bundlePatchFiles()` 只负责校验声明形状，`bundlePatchPaths()` 把它解析成包内绝对路径。

**Evidence** `packages/boot/app-boot/src/profile.ts:55-72`

```ts
export function bundlePatchFiles(bundle: DshBundleManifest): string[] {
  const declared = typeof bundle.patch === 'string' ? [bundle.patch] : bundle.patch
  if (!Array.isArray(declared) || !declared.every(file => typeof file === 'string')) {
    throw new Error('dsh.bundle.patch must be a file path or a list of file paths')
  }
  return declared
}
```
```ts
export function bundlePatchPaths(packageDir: string, bundle: DshBundleManifest): string[] {
  return bundlePatchFiles(bundle).map(file => join(packageDir, file))
}
```

`loadProfileDirectory()` 按 `dsh.profile.bundles` 顺序解析每个 bundle：读 manifest、检查 `dsh.bundle`、检查平台、检查 DSH 版本兼容性、读 patch 文件；失败只跳过该 bundle，不中断整个 profile。

**Evidence** `packages/boot/app-boot/src/profile.ts:791-808`

```ts
  for (const packageName of bundles) {
    try {
      const packageDir = resolveBundleDir(binName, packageName, installAnchor, dir)
      const bundleManifest = readProfileManifest(binName, packageDir)
      const bundle = bundleManifest.dsh?.bundle
      if (bundle === undefined) {
        throw new Error(`${binName}: profile bundle ${JSON.stringify(packageName)} declares no dsh.bundle in its package.json`)
      }
      assertBundlePlatform(bundle.platforms, process.platform)
      // A bundle is not a plugin row, so row admission never reads its own dsh requirements.
      const issue = evaluatePluginCompatibility(bundleManifest, exemptions)
      if (issue !== undefined && !issue.exempted) throw new Error(pluginCompatibilityWarning(issue))
      const patchPaths = bundlePatchPaths(packageDir, bundle)
      const patches = patchPaths.flatMap(patchPath => loadOverlayPatches(binName, patchPath))
      layers.push({ packageName, packageDir, patchPaths, patches })
    } catch (error) {
      skippedBundles.push({ packageName, reason: String(error) })
    }
  }
```

### 4.3 Patch 的代数：insert 与 id-targeted override

一个 patch 文件是顶层 YAML 数组，每个元素是一个 `PatchOptions`：

- `insert: EntryOptions[]`：追加新行；如果同时有 `id`，则插入到该 group 的 `config` 数组；
- `id` + 其他字段：按 id 定位已有行，逐 key 覆盖；
- `name` 是可选断言：与目标行的 `name` 不一致时跳过并警告。

**Evidence** `vendor/include/src/patch.ts:5-16`

```ts
export interface PatchOptions {
  id?: string
  insert?: EntryOptions[]
  name?: string
  config?: any
  group?: boolean | null
  disabled?: boolean | null
  inject?: any
  intercept?: any
  isolate?: any
  [key: string]: any
}
```

`applyPatches()` 先克隆 base，再按顺序处理每个 patch；`insert` 会克隆插入项并 mount 到索引；非 insert patch 必须找到目标，否则只 warn。

**Evidence** `vendor/include/src/patch.ts:136-170`

```ts
    if (insert) {
      if (id && !target) return warn('patch insert: entry %C not found', id)
      const clone = structuredClone(insert)
      if (target) {
        if (!Array.isArray(target.config)) target.config = []
        target.config.push(...clone)
      } else {
        data.push(...clone)
      }
      mount(clone, { type: 'embedded', index, key: 'insert' })
      return
    }

    // the entries of a group config the patch replaces go away with it
    if ('config' in overrides && target.group && Array.isArray(target.config)) {
      unmount(target.config)
    }

    for (const [key, value] of Object.entries(overrides)) {
      target[key] = value
      overridden.set(key, index)
    }
```

【判断】这里最关键的一条：**patch 是“替换 key”，不是“深合并 config”**。如果 patch 提供 `config`，整个 `config` 对象替换目标行的 `config`，不会保留未写出的字段。这就是为什么 bundle README 反复强调“override 必须重述所有想保留的字段”。

**Evidence** `packages/bundle/base/cordis.patch.yml:6-10`

```yaml
# A patch replaces the targeted row's whole `config` rather than merging into
# it, so a row whose value differs by mode does NOT live here: it belongs to
# each mode bundle, keeping any single row down to one bundle layer plus the
# user's. Mode-specific rows appear below only with shared plugin identity and
# neutral defaults; each mode bundle restates its complete configuration.
```

一个具体例子：base 给 `session-query-sqlite` 设置 `path: ':memory:'`、`openAt: never`；web-app 想保持同样行为，也必须完整重述这两个字段。

**Evidence** `packages/bundle/web-app/cordis.patch.yml:27-30`

```yaml
- id: session-query-sqlite
  config:
    path: ':memory:'
    openAt: never
```

### 4.4 层序：谁覆盖谁

`readProfilePatches()` 是层序的唯一权威：

1. `dsh.profile.bundles` 顺序的 bundle patch（每个 bundle 内部再按 `dsh.bundle.patch` 文件顺序）；
2. profile 自己的 `cordis.patch.yml`；
3. `$DSH_HOME/cordis.patch.yml`（home 层，覆盖 profile 层）；
4. `--patch` overlay，按 argv 顺序；
5. telemetry 硬关闭 patch（如果 `DSH_TELEMETRY_DISABLED` 非空且组合里有 telemetry 行）。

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

【判断】作用域从小到大是：bundle（安装方/产品方）< profile（用户）< home（机器级用户偏好）< invocation（本次命令）。后层对同一 id 的行有最终发言权；同一层内后一个 patch 对同一 key 有最终发言权。

### 4.5 为什么根配置是空数组

DSH 不把组合结果写进 `cordis.yml`；根配置始终是空 entry list，所有行来自 patch。`prepareProfile()` 每次启动都重写这个空文件，原因是 Loader 的 tree write-back 会把当前树写回配置文件，若不重写就会把组合后的行烘焙进去，导致下次启动重复插入。

**Evidence** `apps/cli/src/profile-boot.ts:178-199`

```ts
export function prepareProfile(name: string, userLayer = true, fromDefaultProfile?: string): Profile {
  if (fromDefaultProfile !== undefined) initializeProfileFromDefault(name, fromDefaultProfile)
  const profile = loadProfile(NAME, name, INSTALL_ANCHOR, undefined, { userLayer })
  reportSkippedBundles(NAME, profile)
  writeFileSync(join(profile.dir, PROFILE_ROOT_FILENAME), PROFILE_ROOT_CONFIG)
  return profile
}
```

**Evidence** `apps/cli/src/profile-boot.ts:80-84`

```ts
const PROFILE_ROOT_CONFIG = `# dsh profile root — an empty entry list. The tree is composed as patches:
# each bundle in package.json's dsh.profile.bundles, then cordis.patch.yml, then any
# --patch overlays. Edit cordis.patch.yml, not this file.
[]
`
```

### 4.6 Profile 模板与 launcher

shipped template 只有五个：`web`、`headless`、`sdk`、`sdk-minimal`、`acp`；除 `sdk-minimal` 外都是 `base + mode bundle`。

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

CLI 的 profile 选择与 `--patch` 声明：

**Evidence** `apps/cli/src/args.ts:20-30`

```ts
/** Boot a named profile and hand it the invocation's inner arguments. */
interface ProfileInvocation {
  mode: 'profile'
  profile: string
  /** Shipped template that replaces the named profile. */
  fromDefaultProfile?: string | undefined
  /** Extra patch-list overlays applied after the profile's own layer, in argv order. */
  patches: string[]
  /** Everything after the launcher's own flags, verbatim, for injected app plugins. */
  args: string[]
}
```

### 4.7 环境变量层

环境层与配置层是两条独立的链。环境优先级：inherited `process.env` > invoking directory `.env` > `$DSH_HOME/.env`；`loadLayeredEnv()` 会先解析两层，再只填充尚未存在的变量，因此不会覆盖更高优先级的值。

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

【判断】环境层和配置层经常被混为一谈，但它们的覆盖对象不同：环境层决定插件看到的 `process.env`（包括 API key、代理），配置层决定哪些插件行存在、配置是什么。一个 `.env` 不会自动变成某个插件的 config；只有插件显式读 `process.env` 或 `!!js` 表达式才会用到它。

---

## 5. Scope 与 isolate：两种不同的“隔离”

| 机制 | 解决的问题 | 单位 | 可见性规则 | 谁在用 |
|---|---|---|---|---|
| Cordis `isolate` | 同一个 service key 在不同 realm 里可以有不同实现 | entry 或 named group | 子 context 用 realm label 解析 service | preset 中的 provider/consumer group |
| `dsh-scope` | 同一个 registry 里，不同 Agent 的注册/事件互不污染 | Agent / preset revision | 子 scope 看到祖先注册；事件向上冒泡 | `agent.ctx`、preset registry、tool/prompt registry |
| Cordis Fiber | 插件实例的生命周期与清理 | 每次 `ctx.plugin()` | 无“可见性”，只有所有权 | 所有插件 |

### 5.1 Cordis `isolate`：service 实例隔离

`ctx.isolate(name, label)` 创建一个子 context，把 `name` 的解析切到新的 label；同一个 label 可以在多处使用，从而让 provider 和 consumer 共享一个 realm。

**Evidence** `vendor/cordis/src/context.ts:111-130`

```ts
  /**
   * Create a child context with an independent service scope for `name`.
   *
   * Below the returned context, reads and writes of the service `name`
   * resolve against the new label instead of the parent's, so a different
   * implementation can be provided without affecting the parent scope.
   * Passing the same `label` to two `isolate()` calls joins their scopes.
   * The returned context and plugins started below it never fall back to the
   * enclosing plugin's injected `name`, even when `label` equals the parent's
   * label; until a provider in the new scope supplies `name`, reading it throws.
   *
   * @param name — the service name to isolate.
   * @param label — scope label to join; defaults to a fresh unique symbol.
   * @returns a child context whose `name` service resolves in the new scope.
   */
  isolate(name: string, label?: symbol) {
    const shadow = Object.create(this[symbols.isolate])
    shadow[name] = label ?? Symbol(name)
    return this.extend({ [symbols.isolate]: shadow })
  }
```

Loader 把 `isolate` 暴露成 row 字段：`isolate: { planMode: true }` 表示该 entry 用 entry-local realm；`isolate: { planMode: 'some-label' }` 表示用命名的全局 realm。`true` 和字符串 label 的区别由 `LocalRealm`/`GlobalRealm` 实现。

**Evidence** `vendor/loader/src/config/isolate.ts:25-36`

```ts
/** Symbol realm used to isolate service implementations by entry or label. */
export abstract class Realm {
  protected store: Dict<symbol> = Object.create(null)

  abstract get suffix(): string

  access(key: string, create = false) {
    if (create) {
      return this.store[key] ??= Symbol(`${key}${this.suffix}`)
    } else {
      return this.store[key] ?? Symbol(`${key}${this.suffix}`)
    }
  }
```

**Evidence** `vendor/loader/src/config/isolate.ts:79-88`

```ts
    const label = entry.options.isolate?.[name]
    if (!label) return
    if (label === true) {
      realm = entry.realm ??= new LocalRealm(entry)
    } else if (create) {
      realm = realms[label] ??= new GlobalRealm(label)
    } else {
      realm = realms[label]
    }
    return realm?.access(name, create)
  }
```

### 5.2 用 group row 建立共享 realm

一个 `cordis:group` 行可以给一组 provider + consumer 同一个 isolate realm；`group` 本身不是插件，子行在同一个 realm 里解析 service。

**Evidence** `packages/bundle/web-app/presets/standard.patch.yml:48-55`

```yaml
          - id: planning
            name: cordis:group
            group: true
            isolate:
              planMode: true
            config:
              - id: plan-mode
                name: '@deepseek-ai/dsh-plan-mode'
```

【判断】这解决了“同一个进程里，不同 Agent 需要不同 planMode / compaction 实例”的问题：如果 provider 和 consumer 不放在同一个 group/realm，consumer 会读到 Host 根 realm 的实例，而不是 preset 自己的实例。

### 5.3 `dsh-scope`：注册可见性隔离

`createScope(ctx, key)` 在父 fiber 下创建一个 scope fiber，返回的 `scope.ctx` 带有 `kScope` 标记；通过它做的注册既属于该 scope 的生命周期，也只在该 scope 链上可见。

**Evidence** `packages/core/scope/src/index.ts:105-112`

```ts
export interface Scope {
  /** Context through which scope-owned registrations are made. */
  ctx: Context
  /** Exact Cordis disposer, used when nesting this scope in an ordered composite effect. */
  rawDispose: () => Promise<void> | void
  /** Dispose every scope-owned registration; racing calls await the same completion. */
  dispose(): Promise<void>
}
```

**Evidence** `packages/core/scope/src/index.ts:137-150`

```ts
export function createScope(ctx: Context, key: ScopeKey, options?: CreateScopeOptions): Scope {
  if (options?.parent !== undefined) bindScopeParent(key, options.parent)
  const fiber = ctx.plugin(scope)
  const scoped: Context = fiber.ctx.extend({ [kScope]: key })
  let disposing: Promise<void> | undefined
  return {
    ctx: scoped,
    rawDispose: fiber.dispose,
    dispose: () => (disposing ??= quiesceFiber(fiber)),
  }
}
```

事件过滤也沿 scope 链：未打 tag 的 listener 是全局的；打了 tag 的 listener 只接收同一 key 或其后代 key 的事件。

**Evidence** `packages/core/scope/src/index.ts:170-181`

```ts
export function scopeTarget<T extends object>(base: T, key: ScopeKey | undefined): Scoped<T> {
  const baseFilter = (base as { [CordisContext.filter]?: (ctx: Context) => boolean })[CordisContext.filter]
  const carrier = {
    [CordisContext.filter](ctx: Context): boolean {
      if (baseFilter !== undefined && !baseFilter.call(base, ctx)) return false
      const tag = scopeOf(ctx)
      if (tag === undefined) return true
      for (let cursor = key; cursor !== undefined; cursor = scopeParents.get(cursor)) {
        if (cursor === tag) return true
      }
      return false
```

### 5.4 `Agent.ctx` 就是 Agent scope

Agent 构造函数里 `createScope(loopCtx, this)`，然后把 `this.ctx` 指向 `scope.ctx`；因此通过 `agent.ctx` 注册的 tool、prompt section、event listener 只作用于这个 Agent。

**Evidence** `packages/core/agent-loop/src/agent.ts:135-152`

```ts
  constructor(
    private loopCtx: Context,
    public readonly id: SessionId,
    public readonly options: AgentOptions,
    public readonly session: Session,
    projections: LoopProjections,
    lastTurn: number,
    private readonly lifetimeSignal: AbortSignal,
  ) {
    this.requestSurfaceGeneration = session.surface.contentGeneration
    this.dispatch = agentEvents(loopCtx, this)
    this.scope = createScope(loopCtx, this)
    this.ctx = this.scope.ctx
    this.model = new AgentModel(projections.modelSelection, session, options)
    this.inbox = new ReactLoopInbox(projections.inbox, session, this.dispatch)
    this.phase = { kind: 'idle', lastTurn }
    this.runtimeContext = new RuntimeContextProjection(this.ctx, session)
  }
```

### 5.5 Preset：scope + 独立 Loader 子树

Preset registry 在 `register()` 时创建一个 registry-owned scope，然后在该 scope 下挂一棵内存中的 Loader 子树；每个 revision 有自己的 `PresetMount`。

**Evidence** `packages/preset/agent-preset-registry/src/index.ts:129-144`

```ts
  private async activate(record: Definition): Promise<void> {
    const key = {}
    const scope = createScope(this.owner, key)
    try {
      const problem = entryListProblem(record.config.plugins)
      if (problem !== undefined) throw new Error(problem)
      const context = scope.ctx.extend({ baseUrl: record.context.baseUrl })
      const mount = await mountPreset(context, record.config.id, record.config.plugins)
      const generation: Generation = { scope, key, mount, users: 0, retired: false }
      context.effect(() => {
        this.generations.set(key, generation)
        return () => { this.generations.delete(key) }
      }, 'agent-preset.mount')
      record.generation = generation
    } catch (error) {
      record.broken = (error as Error).message
```

`mountPreset()` 会审计失败的 row，并检查“泄漏到 root realm 的 service”；如果有泄漏，preset 挂载直接失败，提示必须使用 isolate realm。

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

【判断】`scope` 与 `isolate` 的分工可以一句话概括：**scope 决定“谁能看到这个注册”，isolate 决定“这个 service key 解析到哪个实例”**。Preset 同时需要两者：它既要让工具/提示词只对一个 Agent 可见（scope），又要让 planMode/compaction 有自己的实例（isolate）。

---

## 6. 生命周期、卸载与重载

### 6.1 Fiber 卸载：从 ACTIVE 到 DISPOSED

Fiber 的 disposer 是一次性的：清除 `uid`、发 `internal/plugin` disposed 事件、从 runtime 的 fiber 列表移除、把 epoch 设为 INACTIVE，然后 `_unload()`；重复 dispose 会等待同一个 `inertia`。

**Evidence** `vendor/cordis/src/fiber.ts:292-325`

```ts
      this.dispose = parent.fiber.effect(() => {
        const remove = runtime.fibers.push(this)
        return async () => {
          this.uid = null
          emitPluginDisposed(this.context, this)
          if (this.ctx.registry.has(runtime.callback)) {
            remove()
          }
          this._setEpoch(INACTIVE)
          if (!this.inertia) {
            this._updateState(() => {
              this.inertia = this._unload()
              return FiberState.UNLOADING
            })
          }
          while (this.inertia) {
            await this.inertia
          }
```

【判断】Fiber 的 owner 是父 fiber 的 effect；因此“父插件卸载”会自动 dispose 所有子插件。这是 DSH 不需要手写“插件依赖图”的原因：依赖通过 service 可用性表达，所有权通过 context/fiber 继承表达。

### 6.2 应用级 shutdown

CLI 的 `runProfile()` 在 boot 前就安装了 SIGTERM/SIGINT 处理和 fail-loud；`dispose()` 依次 dispose 根 fiber 和 proxy，任何失败聚合为 `AggregateError`。

**Evidence** `apps/cli/src/profile-boot.ts:293-323`

```ts
  const app: { current?: Context } = {}
  let disposal: Promise<void> | undefined
  const dispose = (): Promise<void> => disposal ??= (async () => {
    const failures: unknown[] = []
    for (const release of [() => app.current?.fiber.dispose(), disposeProxy]) {
      try { await release() } catch (error) { failures.push(error) }
    }
    if (failures.length > 1) throw new AggregateError(failures, 'dsh: profile cleanup failed')
  })()
```
```ts
    const shutdown = createProcessShutdown(dispose)
    const signalShutdown = new AbortController()
    const interrupt = (code: number): void => {
      signalShutdown.abort()
      shutdown.interrupt(code)
    }
    process.on('SIGTERM', () => { interrupt(0) })
    process.on('SIGINT', () => { interrupt(130) })
    installFailLoud(NAME, process, async () => {
      await app.current?.fiber.dispose()
    })
```

### 6.3 HMR / recomposition

HMR 监视 profile manifest、profile/home patch、每个 `--patch` overlay；文件内容不变时跳过，变化时调用 `reconcileProfile()`，最终进入 app-boot 的 `recomposeProfile()`。

**Evidence** `packages/boot/hmr/src/index.ts:384-414`

```ts
      const manifestPath = join(profile.dir, 'package.json')
      // A file named by several layers or repeated `--patch` options, under any spelling, is watched and compared once.
      const canonicalFiles = new Set<string>()
      const patchFiles = [profile.patchPath, join(profile.home, PROFILE_PATCH_FILENAME), ...profile.overlayPaths].filter((filename) => {
        const canonical = canonicalPath(filename)
        if (canonicalFiles.has(canonical)) return false
        canonicalFiles.add(canonical)
        return true
      })
```
```ts
      for (const filename of patchFiles) await this.watchConfig(filename, () => refresh(false))
      await this.watchConfig(manifestPath, () => refresh(true))
```

`recomposeProfile()` 的顺序非常关键：

1. 记录当前 inactive entries；
2. 计算 successor runtime resolution；
3. 把新 generation 不再列出的 row 先停止，并等待 disposal 完成（此时包仍被映射）；
4. 发布 resolution；
5. 应用新 patch 到 root Include；
6. 等待旧 fiber 结束、Loader settle；
7. 判断新出现的失败；成功后 emit `app-boot/config-reload`。

**Evidence** `packages/boot/app-boot/src/index.ts:361-382`

```ts
    const previousFibers = [...ctx.loader.entries()].flatMap(row => row.fiber === undefined ? [] : [row.fiber])
    const { patches: previous = [], ...includeConfig } = entry.options.config as Include.Config
    const current = withResolution ? ctx.get('pluginPackages')?.resolution : undefined
    const successor = current instanceof ProfileRuntimeResolution ? await current.computeLatestResolution() : undefined
    if (successor !== undefined) {
      const listed = rowIds(structuredClone(patches))
      const composed = rowIds(structuredClone(previous))
      const tree = entry.subgroup?.tree
      const dropped = [...ctx.loader.entries()]
        .filter(row => row.parent.tree === tree && composed.has(row.options.id) && !listed.has(row.options.id))
      const ids = new Set(dropped.map(row => row.options.id))
      const topmost = dropped.filter(row => !ids.has(row.parent.ctx.fiber.entry?.options.id as string))
      stopped = topmost.map(row => ({
        group: row.parent, options: structuredClone(row.options),
        index: row.parent.data.indexOf(row.options),
      }))
```

**Evidence** `packages/boot/app-boot/src/index.ts:403-427`

```ts
    const prepared = prepareProfilePatches(ctx, patches, parentURL, binName)
    applying = true
    const retried = [...new Set([...running, ...withResolution ? [...ctx.loader.entries()].filter(importFailed) : []])]
    const priorData = new Map(retried.map(row => [row, row.parent.data]))
    try {
      await entry.update({ config: { ...includeConfig, patches: prepared } })
    } finally {
      await resume(ctx, retried.filter(row => row.parent.data === priorData.get(row)))
    }
    await Promise.allSettled(previousFibers.map(fiber => fiber.await()))
    await ctx.loader.await()
```
```ts
    const failures = await inactiveEntries(ctx)
    const introduced = failures.filter((failure) => {
```
```ts
    if (introduced.length > 0) throw new Error(activationDiagnostic(binName, introduced, false).trimEnd())
    ctx.emit('app-boot/config-reload')
    return { warnings: failures.map(reloadDiagnostic) }
```

**回滚边界**：如果失败发生在 generation 应用之前，`finally` 会把已停止的 row 按原位置放回，并重新启动 `running` entries；一旦新 generation 已经应用，后续失败只报告，不会整体回滚。

**Evidence** `packages/boot/app-boot/src/index.ts:428-439`

```ts
  } finally {
    // Before the generation applies, the rows removed first and the entries the caller stopped run again.
    if (!applying && (stopped.length > 0 || running.length > 0)) {
      try {
        // Ascending original positions put each row back where it was.
        for (const { group, options, index } of stopped.toSorted((left, right) => left.index - right.index)) {
          // `create` starts the entry but leaves the group's option list as it is; that list is what the next update
          // compares against to remove the row.
          group.data.splice(index, 0, options)
          await group.create(options)
        }
        await resume(ctx, running)
```

### 6.4 Config Editor 的路径

Config Editor 不直接改 Loader 内存；它读写 profile 的 `cordis.patch.yml`，然后通过 `reconcileProfilePatches()` 应用，不重算 runtime resolution，也不重试导入失败的 entry。

**Evidence** `packages/boot/config-editor/src/index.ts:37-46`

```ts
export class ConfigEditor extends Service {
  static inject = ['loader', 'profileContext']

  get documentPath(): string { return this.ownerContext.profileContext.patchPath }
```

**Evidence** `packages/boot/app-boot/src/index.ts:338-342`

```ts
export async function reconcileProfilePatches(
  ctx: Context, patches: PatchOptions[], binName: string, requiredIds: readonly string[] = [],
): Promise<string[]> {
  return (await recompose(ctx, patches, binName, { requiredIds }, false)).warnings
}
```

【判断】HMR 与 Config Editor 的差别是“是否重算 runtime resolution、是否重试 import 失败”。HMR 面向开发/安装变更，可以替换模块；Config Editor 面向配置表单，只改 patch 内容。

---

## 7. 配置优先级总表

| 顺序 | 层 | 由谁写 | 作用范围 | 证据 |
|---:|---|---|---|---|
| 1 | bundle patch（按 `dsh.profile.bundles` 顺序） | bundle 作者/安装者 | 所有使用该 profile 的进程 | `packages/boot/app-boot/src/profile-context.ts:75-81` |
| 2 | profile `cordis.patch.yml` | 用户 / Config Editor / Plugin Manager | 当前 profile | `packages/boot/app-boot/src/profile-context.ts:78` |
| 3 | `$DSH_HOME/cordis.patch.yml` | 用户（机器级） | 所有 profile | `packages/boot/app-boot/src/profile-context.ts:79` |
| 4 | `--patch <file>` overlay | 本次调用者 | 本次进程 | `packages/boot/app-boot/src/profile-context.ts:80` |
| 5 | telemetry 硬关闭 patch | launcher | 本次进程 | `packages/boot/app-boot/src/profile-context.ts:82-84` |
| 6 | app flags 通过 `!!js` 读 `webStartup` 等服务 | app 插件 | 该行本次激活 | `packages/bundle/web-app/cordis.patch.yml:202-208` |
| 7 | 运行时模型选择（per-session/agent） | UI / Agent API | 后续请求 | `packages/core/agent/src/model-selection.ts:113-115` |

补充规则：

- **同一层内**：后一个 patch 覆盖前一个 patch 的同一 key；`config` 是整体替换。
- **同一行**：后层的 `disabled`/`config`/`name` 覆盖前层；`insert` 只追加，不改已有行。
- **`--from-default-profile`**：先复制 shipped template 的 bundle 列表到目标 profile，再按上述层序加载；它不是额外配置层。证据 `apps/cli/src/profile-boot.ts:193-198`。
- **profile 的 `cordis.yml` 不参与覆盖**：它始终是空数组，真正的组合在 patch 层。证据 `apps/cli/src/profile-boot.ts:80-84`。
- **环境变量**：inherited > project `.env` > home `.env`；文件不能设置 bootstrap-only 变量（`PATH`、`DSH_*` 等），home 层例外允许代理/DeepSeek endpoint。证据 `packages/boot/app-boot/src/index.ts:139-163`、`196-198`。

【判断】这个优先级设计把“部署默认值”“产品 surface 默认值”“用户偏好”“本次调试覆盖”分开。代价是 patch 不是深合并：用户改一个字段必须重述整块 `config`，否则其余字段会回到该行在 bundle 中的默认值——更准确地说，会被替换成 patch 里写出的值，未写出的字段直接缺失。

---

## 8. 这套组合模型解决了什么问题

以下为**我的解读**，每条都对应前面已经给出的实现事实；本节不重复粘贴源码块。

1. **一个 launcher 产出多个产品面**：`web`/`headless`/`sdk`/`acp` 不是四份 main，而是四组 bundle。新增 surface 只需要新 bundle + template，不需要新可执行文件。
2. **Provider 可替换，Consumer 不感知**：`ctx.fs`、`ctx.llm`、`ctx.sessionPersistence` 都是 service key；换实现只改 composition。
3. **默认值与覆盖分离**：bundle 提供可工作的默认树，profile/home/`--patch` 逐层覆盖；用户不必 fork 代码。
4. **按 Agent 隔离能力**：preset 用普通 row 列表描述每个 Agent 的工具/提示词；scope 保证注册只对一个 Agent 可见，isolate 保证 service 实例不串。
5. **失败可定位**：每个 row 有稳定 `id`，启动诊断能指出具体 row、模块、错误和 pending service；required 行失败会让启动失败，可选行只警告。
6. **卸载可预测**：所有注册都是 effect，fiber dispose 反向清理；HMR 先停旧行再换新行，失败可在应用前回滚。
7. **配置可热更新**：HMR 监视 manifest/patch/overlay，Config Editor 写 profile patch；两者共用 recomposition 路径，避免两套更新逻辑。

---

## 9. 代价与边界

- **patch 不是深合并**：覆盖 `config` 必须重述想保留的字段。证据 `vendor/include/src/patch.ts:165-170`。
- **row 顺序不等于加载顺序**：依赖由 `inject` 表达；把 row 排错不会导致顺序错误，但会让 patch 覆盖关系难读。证据 `packages/bundle/base/cordis.patch.yml:12-13`、`vendor/cordis/src/fiber.ts:338-347`。
- **preset / profile 不是安全沙箱**：`!!js` 和插件模块都在 Host 进程执行；preset 的 row 列表可以执行任意 Host 代码。证据 `vendor/loader/src/config/entry.ts:104-112`、`vendor/loader/src/config/entry.ts:263-276`。
- **移动 profile 包需要重启**：runtime resolution 的 `replace()` 拒绝“保留了映射但目录变了”的包，返回 `ResolutionRestartRequired`；HMR 把它报告为 `package-moved`。证据 `packages/boot/app-boot/src/index.ts:393-399`。
- **HMR 不是事务性回滚**：只在 generation 应用前恢复被停的 row；应用后的失败保留成功兄弟，不回滚整棵树。证据 `packages/boot/app-boot/src/index.ts:428-439`。
- **isolate 不是自动的**：preset 里提供 service 的 provider 必须和 consumer 放在同一个 `cordis:group`/realm，否则挂载时会被 leak 检查拒绝。证据 `packages/preset/agent-preset-registry/src/mount.ts:210-214`。

**Evidence** `vendor/include/src/patch.ts:165-170`

```ts
    const overridden = keys.get(id) ?? new Map<string, number>()
    keys.set(id, overridden)
    for (const [key, value] of Object.entries(overrides)) {
      target[key] = value
      overridden.set(key, index)
    }
```

**Evidence** `packages/boot/app-boot/src/index.ts:393-399`

```ts
      try {
        publish(ctx, successor)
      } catch (error) {
        if (!(error instanceof ResolutionRestartRequired)) throw error
        // The generation waits for the mappings the rejected publication would change.
        return { warnings: [], restartReason: 'package-moved' }
      }
```

**Evidence** `packages/boot/app-boot/src/index.ts:428-439`

```ts
  } finally {
    // Before the generation applies, the rows removed first and the entries the caller stopped run again.
    if (!applying && (stopped.length > 0 || running.length > 0)) {
      try {
        // Ascending original positions put each row back where it was.
        for (const { group, options, index } of stopped.toSorted((left, right) => left.index - right.index)) {
          // `create` starts the entry but leaves the group's option list as it is; that list is what the next update
          // compares against to remove the row.
          group.data.splice(index, 0, options)
          await group.create(options)
        }
        await resume(ctx, running)
```

**Evidence** `packages/preset/agent-preset-registry/src/mount.ts:210-214`

```ts
  const audit = await auditRows(tree)
  const leaked = leakedServices(ctx, ctx.fiber)
  if (audit.failed.length > 0) throw new Error(audit.failed.join('\n'))
  if (leaked.length > 0) throw new Error(`Preset services require isolate realms: ${leaked.join(', ')}`)
  const mount = { presetId: id, fiber: ctx.fiber, tree, key: scopeOf(ctx) }
```

---

## 10. 与其他页面的连接

- 分层与启动：[01-system-map.md](01-system-map.md)
- Session 事件与投影：后续 `03-session.md`
- Agent turn/step：后续 `05-agent-loop.md`
- Tool pipeline：后续 `06-tools.md`
- API/Client 传输：后续 `11-api-client.md`

---

## 11. 本页读过的文件

- `vendor/cordis/README.md`
- `vendor/cordis/src/context.ts`
- `vendor/cordis/src/service.ts`
- `vendor/cordis/src/registry.ts`
- `vendor/cordis/src/fiber.ts`
- `vendor/cordis/src/events.ts`
- `vendor/cordis/src/reflect.ts`
- `vendor/cordis/src/utils.ts`
- `vendor/loader/src/index.ts`
- `vendor/loader/src/config/entry.ts`
- `vendor/loader/src/config/tree.ts`
- `vendor/loader/src/config/isolate.ts`
- `vendor/loader/src/config/group.ts`
- `vendor/include/src/patch.ts`
- `vendor/include/src/index.ts`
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
- `packages/boot/hmr/src/index.ts`
- `packages/boot/hmr/src/watch-config.ts`
- `packages/boot/config-editor/src/index.ts`
- `packages/boot/plugin-manager/src/index.ts`
- `packages/boot/cmdline/src/index.ts`
- `packages/boot/remote-config/README.md`
- `packages/boot/plugin-market/README.md`
- `packages/bundle/base/cordis.patch.yml`
- `packages/bundle/base/package.json`
- `packages/bundle/web-app/cordis.patch.yml`
- `packages/bundle/web-app/package.json`
- `packages/bundle/web-app/presets/standard.patch.yml`
- `packages/bundle/web-app/src/index.ts`
- `packages/util/official-bundles/src/bundles.ts`
- `packages/preset/agent-preset/src/index.ts`
- `packages/preset/agent-preset-registry/src/index.ts`
- `packages/preset/agent-preset-registry/src/mount.ts`
- `packages/preset/agent-preset-registry/README.md`
- `packages/preset/persona/README.md`
- `packages/preset/persona/src/index.ts`
- `packages/core/scope/src/index.ts`
- `packages/core/scope/README.md`
- `packages/core/agent/src/index.ts`
- `packages/core/agent/src/model-selection.ts`
- `packages/core/agent-default-model/README.md`
- `packages/core/agent-default-model/src/index.ts`
- `packages/core/agent-tool-presentation/README.md`
- `packages/core/session-data/README.md`
- `packages/core/session-data/src/index.ts`
- `packages/core/agent-loop/src/agent.ts`
- `packages/core/agent-loop/src/index.ts`
- `packages/core/tools/src/index.ts`
- `packages/core/system-prompt/src/index.ts`
- `packages/core/session-store/src/index.ts`
- `packages/core/session/src/types.ts`
- `packages/session/session-persistence/src/index.ts`
- `packages/session/session-projection/src/index.ts`
- `packages/fs/fs/src/index.ts`
- `packages/fs/fs-local/src/index.ts`
- `packages/fs/fs-sandbox/src/index.ts`
- `packages/fs/tool-fs/package.json`
- `packages/llm/llm/src/index.ts`
- `packages/api/gateway/src/index.ts`
- `packages/host/webserver/src/index.ts`
- `apps/cli/src/args.ts`
- `apps/cli/src/bin.ts`
- `apps/cli/src/profile-boot.ts`
- `apps/cli/src/process-shutdown.ts`
- `apps/cli/README.md`
- `apps/cli/package.json`
- `apps/web/package.json`
- `apps/web/src/main.ts`
- `docs/architecture.md`
- `docs/cordis-primer.md`
- `packages/README.md`
- `packages/AGENTS.md`

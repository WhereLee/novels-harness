# platform/Dockerfile

- sha256: 248b158b7f089a6ee34358d4e43f480195e55b1160ead901732035103c66c217
- category: config
- loc: 4
- 依据: 本文件源码逐行阅读（代码优先）

## 职责

应用运行镜像定义：把 Maven 产出的可执行 fat jar 落入 `eclipse-temurin:21-jre` 镜像并以其为入口启动，core 与 gateway 复用同一 Dockerfile，仅以构建参数 `APP_JAR` 区分。

## 关键实现

- 基础镜像（L1）：`FROM eclipse-temurin:21-jre`，与父 POM 的 `java.version=21` 对齐；JRE 而非 JDK，镜像内无编译器。
- 构建参数（L2-L3）：`ARG APP_JAR` 无默认值，`COPY ${APP_JAR} /app/app.jar` 直接拷贝宿主机 target 下的 jar；jar 必须由外部先执行 Maven 构建（compose 中通过 `build.args.APP_JAR` 传入，见 docker-compose.yml L70-L71 与 L105-L106）。
- 启动参数（L4）：`java -XX:MaxRAMPercentage=60 -XX:+ExitOnOutOfMemoryError -jar /app/app.jar`；无 `-XX:MaxMetaspaceSize`、无 `-Xms` 固定值。

## 依赖与契约

镜像不自带构建步骤，依赖 CI/本地先产出 `foundation-app-core/target/foundation-app-core-0.1.0-SNAPSHOT.jar` 或 `foundation-app-gateway/target/...jar`；compose 的 healthcheck 依赖镜像内存在 `curl`（docker-compose.yml L74 注释称已实测存在于该镜像）。`MaxRAMPercentage=60` 与 compose 的 `mem_limit`（896m/640m）共同决定堆上限，`ExitOnOutOfMemoryError` 让 OOM 通过进程退出交给 `restart: unless-stopped` 兜底。

## 风险与边界

- `ARG APP_JAR` 无默认值，未传参直接 `docker build` 会在 COPY 阶段失败；这属于显式约束而非缺陷。
- 以 root 运行，未创建非 root 用户，也未声明 `HEALTHCHECK`（健康检查提升到 compose 层）。
- 无 `WORKDIR`/`EXPOSE`，端口仅由应用配置决定；未发现其他显式风险。

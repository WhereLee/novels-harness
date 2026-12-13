package com.btxt.foundation.core;

import java.util.Map;
import java.util.concurrent.TimeUnit;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import org.springframework.context.annotation.Profile;
import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

/**
 * G0-H core SIGTERM 在途验证专用慢端点。
 *
 * <p>仅存在于测试类路径（src/test/java），且只有激活 {@code shutdown-probe} profile 时才会被组件扫描装配；
 * 禁止将其复制到 src/main 或 prod profile（生产探针应改用 actuator）。用途：用真实 TCP 请求占住在途线程，
 * 随后向 JVM 发送 SIGTERM，验证 {@code server.shutdown=graceful} 会等待在途请求完成。
 * 与网关侧 {@code ShutdownProbeEndpoint}（G0-G）同构。
 */
@RestController
@Profile("shutdown-probe")
public class ShutdownProbeEndpoint {

    static final long SLEEP_MILLIS = 5000L;

    private static final Logger log = LoggerFactory.getLogger(ShutdownProbeEndpoint.class);

    @GetMapping("/probe/slow")
    public Map<String, String> slow() throws InterruptedException {
        log.info("shutdown-probe: slow request start (sleep {} ms)", SLEEP_MILLIS);
        TimeUnit.MILLISECONDS.sleep(SLEEP_MILLIS);
        log.info("shutdown-probe: slow request done, responding 200");
        return Map.of("status", "probe-ok");
    }
}

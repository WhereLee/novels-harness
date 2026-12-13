package com.btxt.foundation.gateway;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.core.env.PropertySource;
import org.springframework.core.io.ClassPathResource;

/** 契约 §12 时区口径 + 优雅停机 + prod CORS 无 dev 兜底的配置守卫。 */
class GatewayApplicationConfigYamlTest {

    private static PropertySource<?> load(String name) throws Exception {
        List<PropertySource<?>> sources = new YamlPropertySourceLoader()
                .load(name, new ClassPathResource(name));
        assertThat(sources).isNotEmpty();
        return sources.get(0);
    }

    @Test
    void baseYamlPinsTimezoneShutdownAndDevCorsDefault() throws Exception {
        PropertySource<?> yaml = load("application.yml");
        assertThat(yaml.getProperty("spring.jackson.time-zone")).isEqualTo("Asia/Shanghai");
        assertThat(yaml.getProperty("server.shutdown")).isEqualTo("graceful");
        assertThat(yaml.getProperty("spring.lifecycle.timeout-per-shutdown-phase")).isEqualTo("30s");
        assertThat(yaml.getProperty("btxt.gateway.cors.allowed-origins"))
                .isEqualTo("${BTXT_GATEWAY_CORS_ALLOWED_ORIGINS:http://localhost:5173,http://127.0.0.1:5173}");
    }

    @Test
    void readinessProbesGateOnRedisOnly() throws Exception {
        PropertySource<?> yaml = load("application.yml");
        // E02：网关 readiness 依赖清单=Redis（无 DB）；Kafka/Rabbit 不得进入任何探针分组。
        assertThat(String.valueOf(yaml.getProperty("management.endpoint.health.probes.enabled")))
                .isEqualTo("true");
        assertThat(yaml.getProperty("management.endpoint.health.group.liveness.include"))
                .isEqualTo("livenessState");
        assertThat(yaml.getProperty("management.endpoint.health.group.readiness.include"))
                .isEqualTo("readinessState,redis");
        // 健康详情不外泄：show-details 不得显式开启（默认 never）。
        assertThat(yaml.getProperty("management.endpoint.health.show-details")).isNull();
        assertThat(yaml.getProperty("spring.data.redis.host")).isEqualTo("${REDIS_HOST:redis}");
        assertThat(yaml.getProperty("spring.data.redis.port")).isEqualTo("${REDIS_PORT:6379}");
        assertThat(yaml.getProperty("spring.data.redis.connect-timeout")).isEqualTo("2s");
        assertThat(yaml.getProperty("spring.data.redis.timeout")).isEqualTo("2s");
    }

    @Test
    void prodYamlHasNoDevSecretOrCorsFallbacks() throws Exception {
        PropertySource<?> yaml = load("application-prod.yml");
        assertThat(yaml.getProperty("btxt.security.jwt-secret")).isEqualTo("${BTXT_JWT_SECRET:}");
        assertThat(yaml.getProperty("btxt.gateway.context-secret"))
                .isEqualTo("${BOOKFRIEND_INTERNAL_AUTH_SECRET:}");
        assertThat(yaml.getProperty("btxt.gateway.cors.allowed-origins"))
                .isEqualTo("${BTXT_GATEWAY_CORS_ALLOWED_ORIGINS:}");
    }
}

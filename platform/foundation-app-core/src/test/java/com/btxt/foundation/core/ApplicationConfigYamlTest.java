package com.btxt.foundation.core;

import static org.assertj.core.api.Assertions.assertThat;

import java.util.List;
import org.junit.jupiter.api.Test;
import org.springframework.boot.autoconfigure.AutoConfigurations;
import org.springframework.boot.data.redis.autoconfigure.DataRedisAutoConfiguration;
import org.springframework.boot.data.redis.autoconfigure.DataRedisProperties;
import org.springframework.boot.env.YamlPropertySourceLoader;
import org.springframework.boot.jackson.autoconfigure.JacksonAutoConfiguration;
import org.springframework.boot.jackson.autoconfigure.JacksonProperties;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.core.env.PropertySource;
import org.springframework.core.io.ClassPathResource;
import org.springframework.data.redis.connection.lettuce.LettuceConnectionFactory;

/** 契约 §12 时区口径 + 优雅停机配置守卫（只断言磁盘配置与属性绑定，不依赖启动）。 */
class ApplicationConfigYamlTest {

    private static PropertySource<?> load(String name) throws Exception {
        List<PropertySource<?>> sources = new YamlPropertySourceLoader()
                .load(name, new ClassPathResource(name));
        assertThat(sources).isNotEmpty();
        return sources.get(0);
    }

    @Test
    void baseYamlPinsShanghaiTimezoneAndGracefulShutdown() throws Exception {
        PropertySource<?> yaml = load("application.yml");
        assertThat(yaml.getProperty("spring.jackson.time-zone")).isEqualTo("Asia/Shanghai");
        assertThat(yaml.getProperty("server.shutdown")).isEqualTo("graceful");
        assertThat(yaml.getProperty("spring.lifecycle.timeout-per-shutdown-phase")).isEqualTo("30s");
        // 信任边界：网关为唯一入口，core 通过 Spring 标准机制识别网关注入的客户端 IP。
        assertThat(yaml.getProperty("server.forward-headers-strategy")).isEqualTo("framework");
    }

    @Test
    void prodYamlHasNoDevSecretFallbacks() throws Exception {
        PropertySource<?> yaml = load("application-prod.yml");
        assertThat(yaml.getProperty("btxt.security.jwt-secret")).isEqualTo("${BTXT_JWT_SECRET:}");
        assertThat(yaml.getProperty("btxt.internal.secret"))
                .isEqualTo("${BOOKFRIEND_INTERNAL_AUTH_SECRET:}");
    }

    @Test
    void readinessProbesGateOnMysqlAndRedisOnly() throws Exception {
        PropertySource<?> yaml = load("application.yml");
        // E02：readiness 依赖清单=MySQL/Redis；Kafka/Rabbit 不得进入任何探针分组。
        assertThat(String.valueOf(yaml.getProperty("management.endpoint.health.probes.enabled")))
                .isEqualTo("true");
        assertThat(yaml.getProperty("management.endpoint.health.group.liveness.include"))
                .isEqualTo("livenessState");
        assertThat(yaml.getProperty("management.endpoint.health.group.readiness.include"))
                .isEqualTo("readinessState,db,redis");
        // 健康详情不外泄：show-details 不得显式开启（默认 never）。
        assertThat(yaml.getProperty("management.endpoint.health.show-details")).isNull();
        assertThat(yaml.getProperty("spring.data.redis.host")).isEqualTo("${REDIS_HOST:redis}");
        assertThat(yaml.getProperty("spring.data.redis.port")).isEqualTo("${REDIS_PORT:6379}");
        assertThat(yaml.getProperty("spring.data.redis.connect-timeout")).isEqualTo("2s");
        assertThat(yaml.getProperty("spring.data.redis.timeout")).isEqualTo("2s");
    }

    @Test
    void redisHostAndPortBindToLettuceConnectionFactory() {
        // Boot 4.2 属性名为 spring.data.redis.*（DataRedisProperties）；绑定失败或前缀错误即红。
        new ApplicationContextRunner()
                .withConfiguration(AutoConfigurations.of(DataRedisAutoConfiguration.class))
                .withPropertyValues("spring.data.redis.host=redis-test", "spring.data.redis.port=6380")
                .run(context -> {
                    assertThat(context).hasNotFailed();
                    DataRedisProperties properties = context.getBean(DataRedisProperties.class);
                    assertThat(properties.getHost()).isEqualTo("redis-test");
                    assertThat(properties.getPort()).isEqualTo(6380);
                    LettuceConnectionFactory factory =
                            context.getBean(LettuceConnectionFactory.class);
                    assertThat(factory.getHostName()).isEqualTo("redis-test");
                    assertThat(factory.getPort()).isEqualTo(6380);
                });
    }

    @Test
    void jacksonTimeZonePropertyBinds() {
        new ApplicationContextRunner()
                .withConfiguration(AutoConfigurations.of(JacksonAutoConfiguration.class))
                .withPropertyValues("spring.jackson.time-zone=Asia/Shanghai")
                .run(context -> {
                    assertThat(context).hasNotFailed();
                    JacksonProperties properties = context.getBean(JacksonProperties.class);
                    assertThat(properties.getTimeZone().getID()).isEqualTo("Asia/Shanghai");
                });
    }
}

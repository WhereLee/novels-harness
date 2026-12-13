package com.btxt.foundation.gateway;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import org.junit.jupiter.api.Test;
import org.springframework.mock.env.MockEnvironment;

/** btxt.gateway.cors.allowed-origins 配置化：dev 默认保留既有 origins，prod 拒绝空/本机/通配。 */
class GatewayCorsConfigTest {

    private static final String PROD_SECRET = "prod-secret-0123456789abcdef0123456789abcdef";
    private static final String DEV_SECRET = "dev-only-jwt-secret-change-me-0123456789abcdef";

    private static MockEnvironment env(String... profiles) {
        MockEnvironment environment = new MockEnvironment();
        environment.setActiveProfiles(profiles);
        return environment;
    }

    @Test
    void devDefaultKeepsExistingViteOrigins() {
        GatewaySecurityConfig config = new GatewaySecurityConfig(env(), DEV_SECRET,
                GatewaySecurityConfig.DEFAULT_ALLOWED_ORIGINS);
        assertThat(config.corsConfiguration().getAllowedOrigins())
                .containsExactly("http://localhost:5173", "http://127.0.0.1:5173");
        assertThat(config.corsConfiguration().getAllowCredentials()).isTrue();
    }

    @Test
    void prodUsesConfiguredOriginsOnly() {
        GatewaySecurityConfig config = new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                " https://app.btxt.example.com , https://admin.btxt.example.com ");
        assertThat(config.corsConfiguration().getAllowedOrigins())
                .containsExactly("https://app.btxt.example.com", "https://admin.btxt.example.com");
    }

    @Test
    void prodRejectsBlankOrigins() {
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET, "  "))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("allowed-origins");
    }

    @Test
    void prodRejectsLocalhostOrigin() {
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com,http://localhost:5173"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("localhost");
    }

    @Test
    void prodRejectsLoopbackOrigin() {
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com,http://127.0.0.1:5173"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("127.0.0.1");
    }

    @Test
    void prodRejectsWildcardOrigin() {
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET, "*"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("*");
    }

    @Test
    void prodRejectsUnspecifiedBindAddressOrigin() {
        // G0-J / B-OB2：0.0.0.0 是本机未指定绑定的别名，等同 loopback。
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com,http://0.0.0.0:5173"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("0.0.0.0");
    }

    @Test
    void prodRejectsIpv6LoopbackOrigin() {
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com,http://[::1]:5173"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("[::1]");
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com,http://::1:5173"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("::1");
    }

    @Test
    void prodAcceptsNonAliasOriginsOnly() {
        assertThatCode(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com,https://api.btxt.example.com"))
                .doesNotThrowAnyException();
    }

    // ---- G0-M：host 精确匹配（不区分大小写），合法 IPv6 不再被 ::1 子串误拒 ----

    @Test
    void prodAcceptsLegitimateIpv6Origin() {
        // 子串时代 contains("::1") 会误拒 [2001:db8::1]；精确 host 匹配后必须通过。
        assertThatCode(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://[2001:db8::1]:5173"))
                .doesNotThrowAnyException();
    }

    @org.junit.jupiter.params.ParameterizedTest
    @org.junit.jupiter.params.provider.ValueSource(strings = {
            "http://LOCALHOST:5173", "http://localhost:5173", "http://127.0.0.1:5173",
            "http://0.0.0.0:5173", "http://[::1]:5173", "http://[0:0:0:0:0:0:0:1]:5173",
            "http://::1:5173"})
    void prodRejectsLocalOrInvalidOriginsCaseInsensitively(String origin) {
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com," + origin))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("白名单");
    }

    @Test
    void prodRejectsUppercaseLocalhostAsLocalAddress() {
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com,http://LOCALHOST:5173"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("本机通配地址")
                .hasMessageContaining("LOCALHOST");
    }

    @Test
    void prodRejectsInvalidOriginWithDistinctMessage() {
        // http://::1:5173 无法解析出 host，按无效 origin 拒绝（而非本机地址）。
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com,http://::1:5173"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("无效 origin")
                .hasMessageContaining("http://::1:5173");
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "localhost:5173"))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("无效 origin");
    }

    // ---- G0-O：FQDN 末尾点 / 127.0.0.0/8 / IPv4-mapped IPv6 均视为本机 ----

    @org.junit.jupiter.params.ParameterizedTest
    @org.junit.jupiter.params.provider.ValueSource(strings = {
            "http://localhost.:5173", "http://127.0.0.2:5173",
            "http://[::ffff:127.0.0.1]:5173", "http://[::ffff:7f00:1]:5173"})
    void prodRejectsLoopbackVariantsAsLocal(String origin) {
        assertThatThrownBy(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://app.btxt.example.com," + origin))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("本机通配地址")
                .hasMessageContaining(origin);
    }

    @Test
    void prodStillAcceptsPublicIpv6AndDomains() {
        assertThatCode(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://[2001:db8::1]:5173,https://app.btxt.example.com"))
                .doesNotThrowAnyException();
        // 普通域名不得被本机判定（不做 DNS 解析；example.com 解析结果不影响结论）。
        assertThatCode(() -> new GatewaySecurityConfig(env("prod"), PROD_SECRET,
                "https://localhost.example.com:5173"))
                .doesNotThrowAnyException();
    }
}

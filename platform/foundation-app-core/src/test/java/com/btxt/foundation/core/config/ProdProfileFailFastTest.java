package com.btxt.foundation.core.config;

import static org.assertj.core.api.Assertions.assertThat;
import static org.assertj.core.api.Assertions.assertThatCode;
import static org.assertj.core.api.Assertions.assertThatThrownBy;

import com.btxt.foundation.core.internal.InternalHmacFilter;
import org.junit.jupiter.api.Test;
import org.springframework.boot.test.context.runner.ApplicationContextRunner;
import org.springframework.core.NestedExceptionUtils;
import org.springframework.mock.env.MockEnvironment;

/**
 * 契约 §10：生产 profile 下 BTXT_JWT_SECRET / BOOKFRIEND_INTERNAL_AUTH_SECRET 缺失即启动失败。
 * 负控制用轻量 ApplicationContextRunner（不依赖 MySQL），正向控制证明守卫只按 prod+密钥触发。
 */
class ProdProfileFailFastTest {

    private static final String DEV_DEFAULT_SECRET = "dev-only-jwt-secret-change-me-0123456789abcdef";
    private static final String PROD_SECRET = "prod-secret-0123456789abcdef0123456789abcdef";

    private static ApplicationContextRunner prodRunner() {
        return new ApplicationContextRunner()
                .withInitializer(context -> context.getEnvironment().setActiveProfiles("prod"));
    }

    @Test
    void contextStartupFailsWhenProdAndJwtSecretIsDevDefault() {
        prodRunner()
                .withUserConfiguration(SecurityConfig.class)
                .withPropertyValues("btxt.security.jwt-secret=" + DEV_DEFAULT_SECRET)
                .run(context -> {
                    assertThat(context).hasFailed();
                    Throwable root = NestedExceptionUtils.getMostSpecificCause(context.getStartupFailure());
                    assertThat(root).isInstanceOf(IllegalStateException.class)
                            .hasMessageContaining("BTXT_JWT_SECRET");
                });
    }

    @Test
    void contextStartupFailsWhenProdAndJwtSecretBlank() {
        prodRunner()
                .withUserConfiguration(SecurityConfig.class)
                .withPropertyValues("btxt.security.jwt-secret=")
                .run(context -> {
                    assertThat(context).hasFailed();
                    Throwable root = NestedExceptionUtils.getMostSpecificCause(context.getStartupFailure());
                    assertThat(root).isInstanceOf(IllegalStateException.class)
                            .hasMessageContaining("BTXT_JWT_SECRET");
                });
    }

    @Test
    void securityConfigGuardPassesWhenProdAndSecretProvided() {
        MockEnvironment prod = new MockEnvironment();
        prod.setActiveProfiles("prod");
        assertThatCode(() -> new SecurityConfig(prod, PROD_SECRET)).doesNotThrowAnyException();
    }

    @Test
    void securityConfigKeepsDevDefaultsOutsideProd() {
        MockEnvironment dev = new MockEnvironment();
        assertThatCode(() -> new SecurityConfig(dev, DEV_DEFAULT_SECRET)).doesNotThrowAnyException();
        assertThatCode(() -> new SecurityConfig(dev, "")).doesNotThrowAnyException();
    }

    // ---- G0-M：JWT prod 守卫与内部密钥同口径，拒绝空白与公开 dev 占位值（trim 后判断）----
    // ---- G0-O：占位值判定大小写不敏感（DEV-SECRET / Change-Me / DEV-ONLY* 同样拒绝）----

    @org.junit.jupiter.params.ParameterizedTest
    @org.junit.jupiter.params.provider.ValueSource(strings = {"dev-secret", "change-me",
            " ", "   ", "dev-only-0123456789", "", "  dev-secret  ",
            "DEV-SECRET", "Change-Me", "DEV-ONLY-0123456789", "  Dev-Secret  "})
    void securityConfigRejectsPublicDevPlaceholdersInProd(String secret) {
        MockEnvironment prod = new MockEnvironment();
        prod.setActiveProfiles("prod");
        assertThatThrownBy(() -> new SecurityConfig(prod, secret))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("BTXT_JWT_SECRET")
                .hasMessageContaining("dev-secret")
                .hasMessageContaining("change-me")
                .hasMessageContaining("dev-only*");
    }

    @Test
    void securityConfigRejectsNullSecretInProd() {
        MockEnvironment prod = new MockEnvironment();
        prod.setActiveProfiles("prod");
        assertThatThrownBy(() -> new SecurityConfig(prod, null))
                .isInstanceOf(IllegalStateException.class)
                .hasMessageContaining("BTXT_JWT_SECRET");
    }

    @Test
    void securityConfigPassesStrongSecretInProd() {
        MockEnvironment prod = new MockEnvironment();
        prod.setActiveProfiles("prod");
        assertThatCode(() -> new SecurityConfig(prod, PROD_SECRET)).doesNotThrowAnyException();
    }

    @Test
    void securityConfigKeepsPublicDevValuesOutsideProd() {
        MockEnvironment dev = new MockEnvironment();
        assertThatCode(() -> new SecurityConfig(dev, "dev-secret")).doesNotThrowAnyException();
        assertThatCode(() -> new SecurityConfig(dev, "change-me")).doesNotThrowAnyException();
        assertThatCode(() -> new SecurityConfig(dev, null)).doesNotThrowAnyException();
        // G0-O：非 prod 不得被大小写归一化误杀（守卫只在 prod 生效）。
        assertThatCode(() -> new SecurityConfig(dev, "DEV-SECRET")).doesNotThrowAnyException();
        assertThatCode(() -> new SecurityConfig(dev, "Change-Me")).doesNotThrowAnyException();
        assertThatCode(() -> new SecurityConfig(dev, "DEV-ONLY-0123456789"))
                .doesNotThrowAnyException();
    }

    @Test
    void contextStartupFailsWhenProdAndInternalSecretMissing() {
        prodRunner()
                .withUserConfiguration(InternalHmacFilter.class)
                .run(context -> {
                    assertThat(context).hasFailed();
                    Throwable root = NestedExceptionUtils.getMostSpecificCause(context.getStartupFailure());
                    assertThat(root).isInstanceOf(IllegalStateException.class)
                            .hasMessageContaining("BOOKFRIEND_INTERNAL_AUTH_SECRET");
                });
    }

    @Test
    void contextStartsWithInternalSecretInProd() {
        prodRunner()
                .withUserConfiguration(InternalHmacFilter.class)
                .withPropertyValues("btxt.internal.secret=" + PROD_SECRET)
                .run(context -> {
                    assertThat(context).hasNotFailed();
                    assertThat(context).hasSingleBean(InternalHmacFilter.class);
                });
    }

    @Test
    void internalFilterKeepsDirectPassOutsideProd() {
        MockEnvironment dev = new MockEnvironment();
        assertThatCode(() -> new InternalHmacFilter("", dev)).doesNotThrowAnyException();
    }
}

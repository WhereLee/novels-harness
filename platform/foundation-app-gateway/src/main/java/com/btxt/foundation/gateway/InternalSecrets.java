package com.btxt.foundation.gateway;

import com.btxt.foundation.common.security.DevSecrets;

/**
 * 内部 HMAC 密钥（BOOKFRIEND_INTERNAL_AUTH_SECRET）守卫（G0-J / B-B3）。
 * prod profile 下空白、公开 dev 值（dev-secret/change-me）与 dev-only* 前缀一律启动失败。
 * G0-O：占位值判定委托 common {@link DevSecrets}（大小写不敏感），本类只保留网关错误文案。
 */
final class InternalSecrets {

    private InternalSecrets() {
    }

    static boolean isDevPlaceholder(String secret) {
        return DevSecrets.isPlaceholder(secret);
    }

    static IllegalStateException prodGuardFailure() {
        return new IllegalStateException(
                "生产环境必须设置 BOOKFRIEND_INTERNAL_AUTH_SECRET，禁止使用空白或开发占位值"
                        + "（dev-secret/change-me/dev-only*）");
    }
}

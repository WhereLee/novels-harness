package com.btxt.foundation.common.security;

import java.util.Locale;
import java.util.Set;

/**
 * 开发占位密钥判定（G0-O / A）：prod 启动守卫的统一口径，core 与 gateway 共用。
 *
 * <p>trim 后按 {@link Locale#ROOT} 小写比较：空白、{@code dev-secret}、{@code change-me}
 * 与 {@code dev-only*} 前缀均视为开发占位值（大小写不敏感修复 G0-N 观察 3）。</p>
 */
public final class DevSecrets {

    /** dev-only 前缀（小写口径，比较前已归一化）。 */
    public static final String DEV_ONLY_PREFIX = "dev-only";

    private static final Set<String> PUBLIC_PLACEHOLDERS = Set.of("dev-secret", "change-me");

    private DevSecrets() {
    }

    /**
     * 判定密钥是否为开发占位值。
     *
     * @param value 原始密钥（可为 null）
     * @return true 表示空白或公开 dev 占位值，prod 下必须拒绝
     */
    public static boolean isPlaceholder(String value) {
        String normalized = value == null ? "" : value.trim().toLowerCase(Locale.ROOT);
        return normalized.isEmpty()
                || PUBLIC_PLACEHOLDERS.contains(normalized)
                || normalized.startsWith(DEV_ONLY_PREFIX);
    }
}

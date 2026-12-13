package com.btxt.foundation.common.security;

import static org.assertj.core.api.Assertions.assertThat;

import org.junit.jupiter.params.ParameterizedTest;
import org.junit.jupiter.params.provider.ValueSource;

/** G0-O：DevSecrets 占位值判定（trim + Locale.ROOT 小写；空/dev-secret/change-me/dev-only*）。 */
class DevSecretsTest {

    @ParameterizedTest
    @ValueSource(strings = {"", " ", "   ", "dev-secret", "change-me", "dev-only-0123456789",
            "  dev-secret  ", "DEV-SECRET", "Change-Me", "DEV-ONLY-0123456789",
            "  DeV-OnLy-x  "})
    void placeholderValuesAreRejected(String value) {
        assertThat(DevSecrets.isPlaceholder(value)).isTrue();
    }

    @ParameterizedTest
    @ValueSource(strings = {"prod-secret-0123456789abcdef", "dev-secret-rotated-v2",
            "change-me-later-please", "dev-secretx", "xdev-only-0123", "devonly",
            "dev- only"})
    void strongOrNonPlaceholderValuesPass(String value) {
        assertThat(DevSecrets.isPlaceholder(value)).isFalse();
    }

    @org.junit.jupiter.api.Test
    void nullIsPlaceholder() {
        assertThat(DevSecrets.isPlaceholder(null)).isTrue();
    }
}

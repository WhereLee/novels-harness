package com.btxt.foundation.gateway;

import org.springframework.context.annotation.Bean;
import org.springframework.context.annotation.Configuration;
import org.springframework.context.annotation.Profile;
import org.springframework.core.annotation.Order;
import org.springframework.security.config.annotation.web.builders.HttpSecurity;
import org.springframework.security.config.annotation.web.configurers.AbstractHttpConfigurer;
import org.springframework.security.web.SecurityFilterChain;

/**
 * G0-G 慢端点探针的安全放行：仅测试类路径 + {@code shutdown-probe} profile 生效。
 *
 * <p>主应用 {@link GatewaySecurityConfig#gatewayChain} 对未知路径要求 JWT；探针只用于本地 SIGTERM
 * 在途验证，不引入任何生产行为变更，因此用独立 securityFilterChain 限定只放行 {@code /probe/**}，
 * 其余请求仍走主链。
 */
@Configuration
@Profile("shutdown-probe")
public class ShutdownProbeSecurityConfig {

    @Bean
    @Order(1)
    SecurityFilterChain shutdownProbeChain(HttpSecurity http) throws Exception {
        http.securityMatcher("/probe/**")
                .csrf(AbstractHttpConfigurer::disable)
                .authorizeHttpRequests(auth -> auth.anyRequest().permitAll());
        return http.build();
    }
}

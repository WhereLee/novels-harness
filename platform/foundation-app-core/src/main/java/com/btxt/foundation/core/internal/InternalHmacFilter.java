package com.btxt.foundation.core.internal;

import jakarta.servlet.FilterChain;
import jakarta.servlet.ReadListener;
import jakarta.servlet.ServletException;
import jakarta.servlet.ServletInputStream;
import jakarta.servlet.http.HttpServletRequest;
import jakarta.servlet.http.HttpServletRequestWrapper;
import jakarta.servlet.http.HttpServletResponse;
import java.io.BufferedReader;
import java.io.ByteArrayInputStream;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
import java.util.UUID;
import org.springframework.beans.factory.annotation.Value;
import org.springframework.core.annotation.Order;
import org.springframework.core.env.Environment;
import org.springframework.stereotype.Component;
import org.springframework.web.filter.OncePerRequestFilter;

@Component
@Order(-200)
public class InternalHmacFilter extends OncePerRequestFilter {

    public static final String TS_HEADER = "X-Bookfriend-Timestamp";
    public static final String NONCE_HEADER = "X-Bookfriend-Nonce";
    public static final String SIG_HEADER = "X-Bookfriend-Signature";

    private final String secret;
    private final boolean enforced;
    private final Map<String, Long> nonces = new ConcurrentHashMap<>();

    public InternalHmacFilter(@Value("${btxt.internal.secret:}") String secret,
                              Environment environment) {
        this.secret = secret;
        this.enforced = !secret.isBlank();
        if (!enforced && environment.matchesProfiles("prod")) {
            throw new IllegalStateException("生产环境必须设置 BOOKFRIEND_INTERNAL_AUTH_SECRET");
        }
    }

    @Override
    protected boolean shouldNotFilter(HttpServletRequest request) {
        return !request.getRequestURI().startsWith("/internal/")
                || "OPTIONS".equalsIgnoreCase(request.getMethod());
    }

    @Override
    protected void doFilterInternal(HttpServletRequest request, HttpServletResponse response,
                                    FilterChain chain) throws ServletException, IOException {
        byte[] body = request.getInputStream().readAllBytes();
        if (enforced && !verified(request, body)) {
            reject(response, request);
            return;
        }
        chain.doFilter(new CachedBodyRequest(request, body), response);
    }

    private boolean verified(HttpServletRequest request, byte[] body) {
        String timestamp = request.getHeader(TS_HEADER);
        String nonce = request.getHeader(NONCE_HEADER);
        String signature = request.getHeader(SIG_HEADER);
        if (timestamp == null || nonce == null || nonce.length() < 16 || signature == null) {
            return false;
        }
        long ts;
        try {
            ts = Long.parseLong(timestamp);
        } catch (NumberFormatException error) {
            return false;
        }
        if (Math.abs(Instant.now().getEpochSecond() - ts) > 300) {
            return false;
        }
        String target = request.getRequestURI();
        if (request.getQueryString() != null) {
            target = target + "?" + request.getQueryString();
        }
        if (!com.btxt.foundation.common.HmacSigner.verify(secret, request.getMethod(), target,
                timestamp, nonce, body, signature)) {
            return false;
        }
        return registerNonce(nonce);
    }

    private boolean registerNonce(String nonce) {
        long now = Instant.now().getEpochSecond();
        if (nonces.size() > 10_000) {
            nonces.entrySet().removeIf(entry -> now - entry.getValue() > 600);
        }
        return nonces.putIfAbsent(nonce, now) == null;
    }

    private static void reject(HttpServletResponse response, HttpServletRequest request)
            throws IOException {
        String requestId = request.getHeader("X-Request-Id");
        if (requestId == null || requestId.isBlank()) {
            requestId = UUID.randomUUID().toString();
        }
        response.setStatus(HttpServletResponse.SC_UNAUTHORIZED);
        response.setContentType("application/json");
        response.setCharacterEncoding(StandardCharsets.UTF_8.name());
        response.getWriter().write("{\"code\":\"UNAUTHORIZED\",\"message\":\"内部签名校验失败\","
                + "\"detail\":\"\",\"request_id\":\"" + requestId + "\"}");
    }

    static final class CachedBodyRequest extends HttpServletRequestWrapper {

        private final byte[] body;

        CachedBodyRequest(HttpServletRequest request, byte[] body) {
            super(request);
            this.body = body;
        }

        @Override
        public ServletInputStream getInputStream() {
            ByteArrayInputStream source = new ByteArrayInputStream(body);
            return new ServletInputStream() {
                @Override
                public boolean isFinished() {
                    return source.available() == 0;
                }

                @Override
                public boolean isReady() {
                    return true;
                }

                @Override
                public void setReadListener(ReadListener listener) {
                    throw new UnsupportedOperationException();
                }

                @Override
                public int read() {
                    return source.read();
                }

                @Override
                public int read(byte[] target, int offset, int length) {
                    return source.read(target, offset, length);
                }
            };
        }

        @Override
        public BufferedReader getReader() {
            return new BufferedReader(new InputStreamReader(getInputStream(), StandardCharsets.UTF_8));
        }
    }
}

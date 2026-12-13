package com.btxt.foundation.contract;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.btxt.foundation.common.HmacSigner;
import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;
import java.time.Instant;
import java.util.UUID;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.condition.EnabledIfEnvironmentVariable;

/**
 * 真实 Python 进程的 C0 契约：需要 BTXT_PYTHON_BASE_URL 与
 * BOOKFRIEND_INTERNAL_AUTH_SECRET；未设置时跳过（本地默认不跑）。
 */
@EnabledIfEnvironmentVariable(named = "BTXT_PYTHON_BASE_URL", matches = ".+")
class PythonLiveContractTest {

    private final HttpClient client = HttpClient.newHttpClient();

    @Test
    void javaSignatureAcceptedByPython() throws Exception {
        String base = System.getenv("BTXT_PYTHON_BASE_URL");
        String secret = System.getenv("BOOKFRIEND_INTERNAL_AUTH_SECRET");
        String target = "/api/does-not-exist?probe=1";
        long now = Instant.now().getEpochSecond();
        String nonce = UUID.randomUUID().toString();
        String signature = HmacSigner.sign(secret, "GET", target, Long.toString(now), nonce, new byte[0]);
        HttpResponse<String> signed = send(base, target, Long.toString(now), nonce, signature);
        assertEquals(404, signed.statusCode(), signed.body());

        HttpResponse<String> tampered = send(base, target, Long.toString(now),
                UUID.randomUUID().toString(), "0".repeat(64));
        assertEquals(401, tampered.statusCode(), tampered.body());

        HttpResponse<String> stale = send(base, target, Long.toString(now - 1000),
                UUID.randomUUID().toString(),
                HmacSigner.sign(secret, "GET", target, Long.toString(now - 1000),
                        UUID.randomUUID().toString(), new byte[0]));
        assertEquals(401, stale.statusCode(), stale.body());
    }

    private HttpResponse<String> send(String base, String target, String timestamp,
                                      String nonce, String signature) throws Exception {
        HttpRequest request = HttpRequest.newBuilder(URI.create(base + target))
                .header("X-Bookfriend-Timestamp", timestamp)
                .header("X-Bookfriend-Nonce", nonce)
                .header("X-Bookfriend-Signature", signature)
                .GET()
                .build();
        return client.send(request, HttpResponse.BodyHandlers.ofString());
    }
}

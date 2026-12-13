package com.btxt.foundation.core.internal;

import static org.junit.jupiter.api.Assertions.assertTrue;

import com.btxt.foundation.common.HmacSigner;
import com.sun.net.httpserver.HttpServer;
import java.net.InetSocketAddress;
import java.nio.charset.StandardCharsets;
import java.time.Instant;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.Test;

class PythonImportClientWireTest {

    private static final String SECRET = "wire-test-secret-0123456789";
    private HttpServer server;

    @AfterEach
    void stop() {
        if (server != null) {
            server.stop(0);
        }
    }

    @Test
    void signsAndPostsImport() throws Exception {
        server = HttpServer.create(new InetSocketAddress("127.0.0.1", 0), 0);
        server.createContext("/internal/books/import", exchange -> {
            byte[] body = exchange.getRequestBody().readAllBytes();
            String timestamp = exchange.getRequestHeaders().getFirst(InternalHmacFilter.TS_HEADER);
            String nonce = exchange.getRequestHeaders().getFirst(InternalHmacFilter.NONCE_HEADER);
            String signature = exchange.getRequestHeaders().getFirst(InternalHmacFilter.SIG_HEADER);
            boolean ok = timestamp != null && nonce != null && nonce.length() >= 16
                    && HmacSigner.verify(SECRET, "POST", "/internal/books/import", timestamp, nonce,
                    body, signature)
                    && Math.abs(Instant.now().getEpochSecond() - Long.parseLong(timestamp)) <= 300
                    && new String(body, StandardCharsets.UTF_8).contains("\"book_id\":42");
            byte[] response = "{\"job_id\":\"job-1\"}".getBytes(StandardCharsets.UTF_8);
            exchange.sendResponseHeaders(ok ? 200 : 401, response.length);
            exchange.getResponseBody().write(response);
            exchange.close();
        });
        server.start();
        PythonImportClient client = new PythonImportClient(
                "http://127.0.0.1:" + server.getAddress().getPort(), SECRET);
        String response = client.importBook(7, 42, "a/b.txt", "sha", "书名", 9);
        assertTrue(response.contains("job-1"));
    }
}

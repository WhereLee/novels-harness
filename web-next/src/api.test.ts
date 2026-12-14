import { afterEach, describe, expect, it, vi } from "vitest";
import { readChapter, requestJson } from "./api";
import { isAbortError } from "./lib/errors";

function jsonResponse(
  body: unknown,
  init: { status?: number; statusText?: string } = {},
): Response {
  const status = init.status ?? 200;
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: init.statusText ?? "",
    json: async () => body,
  } as unknown as Response;
}

function abortError(): Error {
  const error = new Error("The operation was aborted.");
  error.name = "AbortError";
  return error;
}

function hangingJsonResponse(status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? "OK" : "Server Error",
    json: () => new Promise<never>(() => {}),
  } as unknown as Response;
}

function wait(ms: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

function abortableFetch(): (url: string, init?: RequestInit) => Promise<Response> {
  return (_url, init) =>
    new Promise<Response>((_resolve, reject) => {
      const signal = init?.signal;
      if (!signal) return;
      if (signal.aborted) {
        reject(abortError());
        return;
      }
      signal.addEventListener("abort", () => reject(abortError()), {
        once: true,
      });
    });
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("requestJson", () => {
  it("parses JSON and attaches an AbortSignal to the fetch", async () => {
    const fetchStub = vi.fn().mockResolvedValue(jsonResponse({ ok: true }));
    vi.stubGlobal("fetch", fetchStub);
    await expect(requestJson<{ ok: boolean }>("/api/x")).resolves.toEqual({
      ok: true,
    });
    const init = fetchStub.mock.calls[0][1] as RequestInit;
    expect(init.signal).toBeInstanceOf(AbortSignal);
  });

  it("maps 401 to an explicit unauthorized ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { detail: "missing token" },
          { status: 401, statusText: "Unauthorized" },
        ),
      ),
    );
    await expect(requestJson("/api/private")).rejects.toMatchObject({
      name: "ApiError",
      status: 401,
      code: "UNAUTHORIZED",
      message: "登录状态已失效，请重新登录。",
    });
  });

  it("keeps the server detail message for other HTTP failures", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ detail: "书不存在" }, { status: 404, statusText: "Not Found" }),
      ),
    );
    await expect(requestJson("/api/books/none")).rejects.toMatchObject({
      status: 404,
      code: "HTTP_404",
      message: "书不存在",
    });
  });

  it("aborts a request that exceeds the timeout", async () => {
    vi.stubGlobal("fetch", vi.fn(abortableFetch()));
    await expect(
      requestJson("/api/slow", {}, { timeoutMs: 5 }),
    ).rejects.toMatchObject({ code: "TIMEOUT" });
  });

  it("rethrows a caller abort as an AbortError", async () => {
    vi.stubGlobal("fetch", vi.fn(abortableFetch()));
    const controller = new AbortController();
    const pending = requestJson("/api/slow", {}, { signal: controller.signal });
    controller.abort();
    const error = await pending.then(
      () => null,
      (reason: unknown) => reason,
    );
    expect(isAbortError(error)).toBe(true);
  });

  it("times out while the response body is still pending", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(hangingJsonResponse()));
    await expect(
      requestJson("/api/hanging-body", {}, { timeoutMs: 50 }),
    ).rejects.toMatchObject({ name: "ApiError", code: "TIMEOUT", status: 0 });
  });

  it("rethrows a caller abort while the response body is still pending", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(hangingJsonResponse()));
    const controller = new AbortController();
    const pending = requestJson(
      "/api/hanging-body",
      {},
      { signal: controller.signal },
    );
    await wait(20);
    controller.abort();
    const error = await pending.then(
      () => null,
      (reason: unknown) => reason,
    );
    expect(isAbortError(error)).toBe(true);
  });

  it("times out while an error response body is still pending", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(hangingJsonResponse(500)),
    );
    await expect(
      requestJson("/api/hanging-error", {}, { timeoutMs: 50 }),
    ).rejects.toMatchObject({ name: "ApiError", code: "TIMEOUT", status: 0 });
  });

  it("turns a network failure into an explicit ApiError", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockRejectedValue(new TypeError("Failed to fetch")),
    );
    await expect(requestJson("/api/x")).rejects.toMatchObject({
      code: "NETWORK",
      status: 0,
    });
  });
});

describe("readChapter aborts", () => {
  it("forwards the caller signal to fetch", async () => {
    const fetchStub = vi.fn(abortableFetch());
    vi.stubGlobal("fetch", fetchStub);
    const controller = new AbortController();
    const pending = readChapter("b1", 2, 10, 20, 8, controller.signal);
    controller.abort();
    const error = await pending.then(
      () => null,
      (reason: unknown) => reason,
    );
    expect(isAbortError(error)).toBe(true);
    expect(String(fetchStub.mock.calls[0][0])).toContain("/api/books/b1/chapters/2");
    expect(String(fetchStub.mock.calls[0][0])).toContain("start=2");
    expect(String(fetchStub.mock.calls[0][0])).toContain("end=28");
  });
});

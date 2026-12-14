import { afterEach, describe, expect, it, vi } from "vitest";
import { isAbortError } from "../../lib/errors";
import { loadCitationSource, normalizeCitationText } from "./source";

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

const baseInput = {
  bookId: "b1",
  chapter: 2,
  line: 10,
  end: 20,
  quote: "张三，走进房间。",
  fallbackTitle: "第二章 引用标题",
};

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("normalizeCitationText", () => {
  it("strips line-number prefixes and punctuation", () => {
    expect(normalizeCitationText("12\t「张三，走进房间。」")).toBe(
      "张三走进房间",
    );
  });
});

describe("loadCitationSource", () => {
  it("returns the fetched source when it still contains the quoted text", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({
          title: "第二章 正文标题",
          text: "10\t张三，走进房间。他看见桌上有一封信。",
        }),
      ),
    );
    const source = await loadCitationSource(baseInput);
    expect(source.mismatch).toBe(false);
    expect(source.title).toBe("第二章 正文标题");
    expect(source.text).toContain("张三，走进房间。");
  });

  it("flags a mismatch when the chapter text no longer contains the quote", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse({ title: "", text: "10\t张三停在门口。" }),
      ),
    );
    const source = await loadCitationSource(baseInput);
    expect(source.mismatch).toBe(true);
    expect(source.title).toBe("第二章 引用标题");
  });

  it("does not flag a mismatch when the quote is empty", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(jsonResponse({ title: "t", text: "任意正文" })),
    );
    const source = await loadCitationSource({ ...baseInput, quote: "" });
    expect(source.mismatch).toBe(false);
  });

  it("aborts the in-flight chapter request through the signal", async () => {
    const fetchStub = vi.fn(
      (_url: string, init?: RequestInit) =>
        new Promise<Response>((_resolve, reject) => {
          const signal = init?.signal;
          signal?.addEventListener("abort", () => {
            const error = new Error("aborted");
            error.name = "AbortError";
            reject(error);
          });
        }),
    );
    vi.stubGlobal("fetch", fetchStub);
    const controller = new AbortController();
    const pending = loadCitationSource(baseInput, controller.signal);
    controller.abort();
    const error = await pending.then(
      () => null,
      (reason: unknown) => reason,
    );
    expect(isAbortError(error)).toBe(true);
    const init = fetchStub.mock.calls[0][1] as RequestInit;
    expect((init.signal as AbortSignal).aborted).toBe(true);
  });

  it("surfaces the server message when the chapter cannot be read", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        jsonResponse(
          { detail: "章节不存在" },
          { status: 404, statusText: "Not Found" },
        ),
      ),
    );
    await expect(loadCitationSource(baseInput)).rejects.toThrow("章节不存在");
  });
});

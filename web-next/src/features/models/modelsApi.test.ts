import { afterEach, describe, expect, it, vi } from "vitest";
import { isAbortError } from "../../lib/errors";
import { listModels, selectModel } from "./modelsApi";

function deferred<T>() {
  let resolve!: (value: T) => void;
  let reject!: (reason?: unknown) => void;
  const promise = new Promise<T>((res, rej) => {
    resolve = res;
    reject = rej;
  });
  return { promise, resolve, reject };
}

function jsonResponse(body: unknown): Response {
  return {
    ok: true,
    status: 200,
    statusText: "OK",
    json: async () => body,
  } as unknown as Response;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("modelsApi", () => {
  it("lists models through the shared request helper", async () => {
    const fetchStub = vi
      .fn()
      .mockResolvedValue(jsonResponse({ current: "m1", models: [] }));
    vi.stubGlobal("fetch", fetchStub);
    await expect(listModels()).resolves.toEqual({ current: "m1", models: [] });
    expect(fetchStub.mock.calls[0][0]).toBe("/api/models");
  });

  it("resolves a single switch", async () => {
    const fetchStub = vi
      .fn()
      .mockResolvedValue(jsonResponse({ current: "b", models: [] }));
    vi.stubGlobal("fetch", fetchStub);
    await expect(selectModel("b")).resolves.toEqual({ current: "b", models: [] });
    const init = fetchStub.mock.calls[0][1] as RequestInit;
    expect(init.method).toBe("POST");
    expect(init.body).toBe(JSON.stringify({ alias: "b" }));
  });

  it("aborts the older switch and ignores its late response", async () => {
    const first = deferred<Response>();
    const second = deferred<Response>();
    const fetchStub = vi
      .fn()
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);
    vi.stubGlobal("fetch", fetchStub);

    const firstCall = selectModel("a");
    const secondCall = selectModel("b");
    const firstSignal = (fetchStub.mock.calls[0][1] as RequestInit)
      .signal as AbortSignal;
    expect(firstSignal.aborted).toBe(true);

    // The first (older) server reply arrives last; it must not win.
    second.resolve(jsonResponse({ current: "b", models: [] }));
    first.resolve(jsonResponse({ current: "a", models: [] }));
    await expect(secondCall).resolves.toEqual({ current: "b", models: [] });
    const error = await firstCall.then(
      () => null,
      (reason: unknown) => reason,
    );
    expect(isAbortError(error)).toBe(true);
  });
});

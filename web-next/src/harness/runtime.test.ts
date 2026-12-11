import { afterEach, describe, expect, it, vi } from "vitest";
import { SessionRuntime } from "./runtime";
import { assistantEntry, makeItem, makeSnapshot, userEntry } from "./testing";

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("SessionRuntime submissions", () => {
  it("shows an immediate echo and retires it on the durable message", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ accepted: true }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const runtime = new SessionRuntime("s1", { url: "ws://test/api/remote.mux" });
    runtime.store.proposeBaseline(
      makeSnapshot({
        seq: 4,
        messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi")],
      }),
    );
    runtime.store.acceptBaseline();

    await runtime.submit("draft");
    const pending = runtime.store.getState().pending;
    expect(pending).toHaveLength(1);
    expect(pending[0]).toMatchObject({
      text: "draft",
      state: "accepted",
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const clientMessageId = pending[0].clientMessageId;

    runtime.store.applyItem(
      makeItem(5, [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              userEntry(5, "draft", clientMessageId),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ]),
    );
    expect(runtime.store.getState().pending).toEqual([]);
  });

  it("keeps a failed submission visible until it is dismissed", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      status: 409,
      statusText: "Conflict",
      json: async () => ({ detail: "turn already running" }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const runtime = new SessionRuntime("s1", { url: "ws://test/api/remote.mux" });
    await runtime.submit("nope");
    const pending = runtime.store.getState().pending;
    expect(pending).toHaveLength(1);
    expect(pending[0]).toMatchObject({
      text: "nope",
      state: "failed",
      error: "turn already running",
    });
    runtime.dismissFailed();
    expect(runtime.store.getState().pending).toEqual([]);
  });

  it("surfaces a cancel failure without touching the transcript", async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: false,
      statusText: "Bad",
      json: async () => ({ detail: "stop failed" }),
    });
    vi.stubGlobal("fetch", fetchMock);
    const runtime = new SessionRuntime("s1", { url: "ws://test/api/remote.mux" });
    await runtime.cancelTurn();
    expect(runtime.store.getState().status).toBe("error");
    expect(runtime.store.getState().lastError).toBe("stop failed");
    expect(runtime.store.getState().rows.transcript).toBeUndefined();
  });
});

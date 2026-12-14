import { describe, expect, it, vi } from "vitest";
import { ProjectionStore } from "./store";
import { MuxTransport } from "./transport";
import {
  FakeScheduler,
  FakeSocket,
  assistantEntry,
  makeItem,
  makeSnapshot,
  userEntry,
} from "./testing";

function setup(manualPages = false) {
  FakeSocket.reset();
  const scheduler = new FakeScheduler();
  const store = new ProjectionStore("s1");
  const pages: unknown[] = [];
  const urls: string[] = [];
  const pageResolvers: Array<(value: unknown) => void> = [];
  const sockets: FakeSocket[] = [];
  const transport = new MuxTransport(store, {
    sessionId: "s1",
    url: "ws://test/api/remote.mux",
    createSocket: (url) => {
      const socket = new FakeSocket(url);
      sockets.push(socket);
      return socket;
    },
    fetchPage: (url) => {
      urls.push(url);
      if (manualPages) {
        return new Promise((resolve) => pageResolvers.push(resolve));
      }
      return Promise.resolve(pages.shift());
    },
    setTimer: scheduler.setTimer,
    clearTimer: scheduler.clearTimer,
    reconnectDelays: [500],
  });
  const socket = () => sockets[sockets.length - 1];
  const flush = () => new Promise((resolve) => setTimeout(resolve, 0));
  return {
    transport,
    store,
    scheduler,
    pages,
    urls,
    sockets,
    pageResolvers,
    socket,
    flush,
  };
}

function allKeyPatches(seq: number) {
  return [
    {
      key: "transcript",
      value: {
        messages: [
          userEntry(1, "hello", "u1"),
          assistantEntry(2, "hi"),
          userEntry(seq, "after repair"),
        ],
      },
      stateVersion: 2,
      viewSchema: "transcript.v2",
    },
    { key: "sessionList", value: null },
    { key: "activeTurn", value: null },
    { key: "latestTurn", value: null },
    { key: "pendingAsk", value: null },
  ];
}

function openLive(
  env: ReturnType<typeof setup>,
  seq = 4,
): void {
  env.transport.connect();
  env.socket().open();
  env.socket().receive(
    makeSnapshot({
      seq,
      messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi")],
    }),
  );
}

describe("MuxTransport", () => {
  it("opens, accepts the baseline and goes live", () => {
    const env = setup();
    openLive(env);
    expect(env.store.getState().status).toBe("live");
    expect(env.store.getState().cursor).toBe(4);
    const sent = env.socket().sentFrames();
    expect(sent[0]).toEqual({
      type: "open",
      streamId: "st1",
      sessionId: "s1",
      afterSeq: 0,
    });
    expect(sent[1]).toEqual({
      type: "accept",
      streamId: "st1",
      generation: 1,
      seq: 4,
    });
  });

  it("detects a dropped frame and repairs it through the unary page", async () => {
    const env = setup();
    openLive(env);
    env.socket().receive(makeItem(5, []));
    expect(env.store.getState().cursor).toBe(5);

    env.transport.debugDropNextItem();
    env.socket().receive(makeItem(6, []));
    expect(env.store.getState().cursor).toBe(5);

    env.pages.push(makeItem(7, allKeyPatches(7), { repair: true }));
    env.socket().receive(makeItem(7, []));
    expect(env.store.getState().status).toBe("repairing");
    await env.flush();

    const state = env.store.getState();
    expect(state.status).toBe("live");
    expect(state.cursor).toBe(7);
    expect(state.repairs).toBe(1);
    expect(env.urls[0]).toContain("afterSeq=5");
    expect(env.urls[0]).toContain("generation=1");
  });

  it("keeps the old projection until a reconnect baseline is accepted", () => {
    const env = setup();
    openLive(env, 2);
    env.transport.debugDelayAccept(10);
    env.socket().serverClose();
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.scheduler.pending).toBe(1);

    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    second.receive(
      makeSnapshot({
        generation: 2,
        seq: 6,
        messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi"), userEntry(6, "new")],
      }),
    );
    expect(env.store.getState().status).toBe("awaiting_accept");
    const before = env.store.getState().rows.transcript?.value as {
      messages: unknown[];
    };
    expect(before.messages).toHaveLength(2);

    env.scheduler.runNext();
    const state = env.store.getState();
    expect(state.status).toBe("live");
    expect(state.generation).toBe(2);
    expect(state.cursor).toBe(6);
    const after = state.rows.transcript?.value as { messages: unknown[] };
    expect(after.messages).toHaveLength(3);
  });

  it("ignores stale-generation items and applies current ones", () => {
    const env = setup();
    openLive(env);
    env.socket().receive(makeItem(4, [], { generation: 0 }));
    expect(env.store.getState().cursor).toBe(4);
    env.socket().receive(makeItem(5, [], { generation: 1 }));
    expect(env.store.getState().cursor).toBe(5);
  });

  it("treats carrier-lost as reconnectable and session-ended as terminal", () => {
    const env = setup();
    openLive(env);
    env.socket().receive({
      type: "end",
      streamId: "st1",
      generation: 1,
      reason: "carrier-lost",
    });
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.scheduler.pending).toBe(1);

    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    second.receive(makeSnapshot({ generation: 2, seq: 4 }));
    second.receive({
      type: "end",
      streamId: "st1",
      generation: 2,
      reason: "session-ended",
    });
    expect(env.store.getState().status).toBe("ended");
    expect(env.scheduler.pending).toBe(0);
  });

  it("fails closed on protocol errors without reconnecting", () => {
    const env = setup();
    openLive(env);
    env.socket().receive({
      type: "error",
      streamId: "st1",
      generation: 1,
      error: { code: "ACCESS_DENIED", message: "denied" },
    });
    expect(env.store.getState().status).toBe("error");
    expect(env.store.getState().lastError).toContain("ACCESS_DENIED");
    expect(env.scheduler.pending).toBe(0);
  });

  it("fails closed on a malformed server frame", () => {
    const env = setup();
    env.transport.connect();
    env.socket().open();
    env.socket().onmessage?.({ data: "not json" });
    expect(env.store.getState().status).toBe("error");
  });

  it("rejects a repair page that misses an applied key", async () => {
    const env = setup();
    openLive(env);
    env.pages.push(
      makeItem(
        6,
        [
          {
            key: "transcript",
            value: { messages: [] },
            stateVersion: 2,
            viewSchema: "transcript.v2",
          },
        ],
        { repair: true },
      ),
    );
    env.socket().receive(makeItem(6, []));
    expect(env.store.getState().status).toBe("repairing");
    await env.flush();
    expect(env.store.getState().status).toBe("error");
    expect(env.store.getState().lastError).toContain("does not cover");
  });

  it("reconnects and rewinds the baseline when the server ends with resync", () => {
    const env = setup();
    openLive(env, 4);
    env.socket().receive({
      type: "end",
      streamId: "st1",
      generation: 1,
      reason: "resync",
    });
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.scheduler.pending).toBe(1);
    expect(env.scheduler.nextDelay()).toBe(500);

    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    expect(second.sentFrames()[0]).toEqual({
      type: "open",
      streamId: "st1",
      sessionId: "s1",
      afterSeq: 0,
    });
    second.receive(
      makeSnapshot({
        generation: 2,
        seq: 2,
        messages: [assistantEntry(2, "rewound")],
      }),
    );
    const state = env.store.getState();
    expect(state.status).toBe("live");
    expect(state.generation).toBe(2);
    expect(state.cursor).toBe(2);
    const transcript = state.rows.transcript?.value as { messages: unknown[] };
    expect(transcript.messages).toHaveLength(1);
    expect(
      second.sentFrames().filter((frame) => frame.type === "accept"),
    ).toEqual([{ type: "accept", streamId: "st1", generation: 2, seq: 2 }]);
  });

  it("resyncs when the server answers a reconnect open with STALE_CURSOR", () => {
    const env = setup();
    openLive(env, 4);
    env.socket().serverClose();
    expect(env.store.getState().status).toBe("reconnecting");
    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    second.receive({
      type: "error",
      streamId: "st1",
      generation: 2,
      error: { code: "STALE_CURSOR", message: "afterSeq is ahead of the session" },
    });
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.scheduler.pending).toBe(1);

    env.scheduler.runNext();
    const third = env.socket();
    third.open();
    expect(third.sentFrames()[0]).toEqual({
      type: "open",
      streamId: "st1",
      sessionId: "s1",
      afterSeq: 0,
    });
    third.receive(makeSnapshot({ generation: 3, seq: 2 }));
    expect(env.store.getState().status).toBe("live");
    expect(env.store.getState().cursor).toBe(2);
  });

  it("keeps two independent transports converged on the same seqs", () => {
    const tabA = setup();
    const tabB = setup();
    openLive(tabA, 2);
    openLive(tabB, 2);
    const patch = [
      {
        key: "transcript",
        value: {
          messages: [
            userEntry(1, "hello", "u1"),
            assistantEntry(2, "hi"),
            userEntry(3, "two tabs", "x3"),
          ],
        },
        stateVersion: 2,
        viewSchema: "transcript.v2",
      },
    ];
    tabA.socket().receive(makeItem(3, patch));
    tabB.socket().receive(makeItem(3, patch));
    const summarize = (store: ProjectionStore) => {
      const state = store.getState();
      const transcript = state.rows.transcript?.value as {
        messages: Array<{ seq: number; message: { id?: string } }>;
      };
      return {
        cursor: state.cursor,
        count: transcript.messages.length,
        ids: transcript.messages.map((entry) => entry.message.id ?? `seq:${entry.seq}`),
      };
    };
    expect(summarize(tabA.store)).toEqual(summarize(tabB.store));
    expect(summarize(tabA.store).ids).toContain("x3");
  });

  it("drops an in-flight repair page once the carrier reconnects", async () => {
    const env = setup(true);
    openLive(env, 4);
    env.socket().receive(makeItem(6, []));
    expect(env.store.getState().status).toBe("repairing");

    env.socket().serverClose();
    expect(env.store.getState().status).toBe("reconnecting");
    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    second.receive(
      makeSnapshot({
        generation: 2,
        seq: 6,
        messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi"), userEntry(6, "new")],
      }),
    );
    expect(env.store.getState().status).toBe("live");
    expect(env.store.getState().generation).toBe(2);

    env.pageResolvers[0](makeItem(6, allKeyPatches(6), { repair: true, generation: 1 }));
    await env.flush();
    const state = env.store.getState();
    expect(state.status).toBe("live");
    expect(state.generation).toBe(2);
    expect(state.cursor).toBe(6);
    expect(state.lastError).toBeNull();
  });

  it("does not apply a repair page while the new baseline awaits accept", async () => {
    const env = setup(true);
    openLive(env, 4);
    env.transport.debugDelayAccept(50);
    env.socket().receive(makeItem(6, []));
    env.socket().serverClose();
    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    second.receive(makeSnapshot({ generation: 2, seq: 6 }));
    expect(env.store.getState().status).toBe("awaiting_accept");

    env.pageResolvers[0](makeItem(6, allKeyPatches(6), { repair: true, generation: 1 }));
    await env.flush();
    expect(env.store.getState().status).toBe("awaiting_accept");
    env.scheduler.runNext();
    expect(env.store.getState().status).toBe("live");
    expect(env.store.getState().generation).toBe(2);
  });

  it("schedules a single reconnect when carrier-lost precedes the close", () => {
    const env = setup();
    openLive(env, 4);
    const socket = env.socket();
    socket.receive({
      type: "end",
      streamId: "st1",
      generation: 1,
      reason: "carrier-lost",
    });
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.scheduler.pending).toBe(1);
    socket.onclose?.();
    expect(env.scheduler.pending).toBe(1);
    env.scheduler.runNext();
    expect(env.sockets).toHaveLength(2);
  });

  it("survives connect, dispose and connect with one live socket", () => {
    const env = setup();
    env.transport.connect();
    const first = env.socket();
    first.open();
    env.transport.dispose();
    expect(first.closed).toBe(true);
    env.transport.connect();
    const second = env.socket();
    expect(second).not.toBe(first);
    second.open();
    expect(second.sentFrames().filter((frame) => frame.type === "open")).toHaveLength(1);
    expect(env.scheduler.pending).toBe(0);
    second.serverClose();
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.scheduler.pending).toBe(1);
  });

  it("fails closed on an item from a future generation", () => {
    const env = setup();
    openLive(env);
    env.socket().receive(makeItem(5, [], { generation: 2 }));
    expect(env.store.getState().status).toBe("error");
    expect(env.store.getState().lastError).toContain("ahead of the connection");
  });

  it("rejects a repair page behind the cursor", async () => {
    const env = setup();
    openLive(env);
    env.socket().receive(makeItem(5, []));
    expect(env.store.getState().cursor).toBe(5);
    env.pages.push(makeItem(4, allKeyPatches(4), { repair: true }));
    env.socket().receive(makeItem(7, []));
    await env.flush();
    expect(env.store.getState().status).toBe("error");
    expect(env.store.getState().lastError).toContain("behind the cursor");
  });

  it("rejects a duplicate open of the staged generation and clears its timer", () => {
    const env = setup();
    env.transport.debugDelayAccept(50);
    env.transport.connect();
    env.socket().open();
    env.socket().receive(makeSnapshot({ generation: 1, seq: 4 }));
    expect(env.store.getState().status).toBe("awaiting_accept");
    expect(env.scheduler.pending).toBe(1);

    env.socket().receive(makeSnapshot({ generation: 1, seq: 4 }));
    expect(env.store.getState().status).toBe("error");
    expect(env.scheduler.pending).toBe(0);
  });

  it("replaces a staged baseline when a newer generation opens", () => {
    const env = setup();
    env.transport.debugDelayAccept(50);
    env.transport.connect();
    env.socket().open();
    env.socket().receive(makeSnapshot({ generation: 1, seq: 4 }));
    env.socket().receive(makeSnapshot({ generation: 2, seq: 6 }));
    expect(env.store.getState().status).toBe("awaiting_accept");
    expect(env.scheduler.pending).toBe(1);
    env.scheduler.runNext();
    expect(env.store.getState().status).toBe("live");
    expect(env.store.getState().generation).toBe(2);
    const accepts = env.socket().sentFrames().filter((frame) => frame.type === "accept");
    expect(accepts).toEqual([
      { type: "accept", streamId: "st1", generation: 2, seq: 6 },
    ]);
  });

  it("fails closed when the server resets its generation", () => {
    const env = setup();
    openLive(env);
    env.socket().receive(makeSnapshot({ generation: 0, seq: 4 }));
    expect(env.store.getState().status).toBe("error");
    expect(env.store.getState().lastError).toContain("stale");
  });

  it("ignores late frames from a socket that was replaced", () => {
    const env = setup();
    openLive(env);
    const first = env.socket();
    first.serverClose();
    expect(env.store.getState().status).toBe("reconnecting");
    first.receive(makeItem(5, []));
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.store.getState().cursor).toBe(4);

    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    second.receive(makeSnapshot({ generation: 2, seq: 4 }));
    second.receive(makeItem(5, [], { generation: 2 }));
    expect(env.store.getState().status).toBe("live");
    expect(env.store.getState().cursor).toBe(5);
  });

  it("clears a pending accept timer when the carrier closes", () => {
    const env = setup();
    openLive(env);
    env.transport.debugDelayAccept(50);
    env.socket().serverClose();
    expect(env.scheduler.nextDelay()).toBe(500);
    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    second.receive(makeSnapshot({ generation: 2, seq: 4 }));
    expect(env.scheduler.nextDelay()).toBe(50);
    second.serverClose();
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.scheduler.nextDelay()).toBe(500);
  });

  it("reconnects when carrier-lost ends the staged generation", () => {
    const env = setup();
    openLive(env);
    env.transport.debugDelayAccept(100);
    env.socket().serverClose();
    env.scheduler.runNext();
    const second = env.socket();
    second.open();
    second.receive(makeSnapshot({ generation: 2, seq: 4 }));
    expect(env.store.getState().status).toBe("awaiting_accept");
    second.receive({
      type: "end",
      streamId: "st1",
      generation: 2,
      reason: "carrier-lost",
    });
    expect(env.store.getState().status).toBe("reconnecting");
    expect(env.scheduler.nextDelay()).toBe(500);
  });

  it("fails explicitly when the repair page answers with a non-2xx status", async () => {
    FakeSocket.reset();
    const fetchStub = vi.fn().mockResolvedValue({
      ok: false,
      status: 503,
      statusText: "Service Unavailable",
      json: async () => ({ detail: "upstream unavailable" }),
    });
    vi.stubGlobal("fetch", fetchStub);
    try {
      const scheduler = new FakeScheduler();
      const store = new ProjectionStore("s1");
      const transport = new MuxTransport(store, {
        sessionId: "s1",
        url: "ws://test/api/remote.mux",
        createSocket: (url) => new FakeSocket(url),
        setTimer: scheduler.setTimer,
        clearTimer: scheduler.clearTimer,
      });
      transport.connect();
      const socket = FakeSocket.instances[0];
      socket.open();
      socket.receive(
        makeSnapshot({
          seq: 4,
          messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi")],
        }),
      );
      socket.receive(makeItem(6, []));
      expect(store.getState().status).toBe("repairing");
      expect(fetchStub).toHaveBeenCalledTimes(1);
      await new Promise((resolve) => setTimeout(resolve, 0));
      expect(store.getState().status).toBe("error");
      expect(store.getState().lastError).toContain("HTTP 503 Service Unavailable");
      expect(store.getState().lastError).not.toContain("repair item");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("keeps frame validation for a 2xx repair page body", async () => {
    FakeSocket.reset();
    const fetchStub = vi.fn().mockResolvedValue({
      ok: true,
      status: 200,
      statusText: "OK",
      json: async () => ({ type: "item", streamId: "st1", generation: 1, seq: 6, patches: [] }),
    });
    vi.stubGlobal("fetch", fetchStub);
    try {
      const scheduler = new FakeScheduler();
      const store = new ProjectionStore("s1");
      const transport = new MuxTransport(store, {
        sessionId: "s1",
        url: "ws://test/api/remote.mux",
        createSocket: (url) => new FakeSocket(url),
        setTimer: scheduler.setTimer,
        clearTimer: scheduler.clearTimer,
      });
      transport.connect();
      const socket = FakeSocket.instances[0];
      socket.open();
      socket.receive(
        makeSnapshot({
          seq: 4,
          messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi")],
        }),
      );
      socket.receive(makeItem(6, []));
      await new Promise((resolve) => setTimeout(resolve, 0));
      expect(store.getState().status).toBe("error");
      expect(store.getState().lastError).toContain("did not return a repair item");
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("fails on a connection-level error frame without streamId or generation", () => {
    const env = setup();
    openLive(env);
    env.socket().receive({
      type: "error",
      error: { code: "ACCESS_DENIED", message: "denied" },
    });
    expect(env.store.getState().status).toBe("error");
    expect(env.store.getState().lastError).toBe("ACCESS_DENIED: denied");
    expect(env.scheduler.pending).toBe(0);
  });

  it("does not drop a connection-level error as a stale generation", () => {
    const env = setup();
    openLive(env);
    env.socket().receive({
      type: "error",
      streamId: "",
      generation: 0,
      error: { code: "PROTOCOL_ERROR", message: "frame must be an object" },
    });
    expect(env.store.getState().status).toBe("error");
    expect(env.store.getState().lastError).toContain("PROTOCOL_ERROR");
  });

  it("still ignores a stale stream-scoped error frame", () => {
    const env = setup();
    openLive(env);
    env.socket().receive({
      type: "error",
      streamId: "st1",
      generation: 0,
      error: { code: "STALE_GENERATION", message: "old generation" },
    });
    expect(env.store.getState().status).toBe("live");
  });
});

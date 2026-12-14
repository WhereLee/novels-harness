import { describe, expect, it, vi } from "vitest";
import { ProtocolViolation, decodeServerFrame } from "./contract";
import { ProjectionStore } from "./store";
import { assistantEntry, makeItem, makeSnapshot, userEntry } from "./testing";

function liveStore(options: { activeText?: string | null; ask?: { question: string; options?: string[] } | null } = {}) {
  const store = new ProjectionStore("s1");
  store.proposeBaseline(
    makeSnapshot({
      seq: 4,
      messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi")],
      activeText: options.activeText ?? null,
      ask: options.ask ?? null,
    }),
  );
  store.acceptBaseline();
  return store;
}

describe("ProjectionStore baseline", () => {
  it("keeps old rows until the new baseline is accepted", () => {
    const store = liveStore();
    store.proposeBaseline(
      makeSnapshot({ seq: 6, messages: [assistantEntry(6, "new")] }),
    );
    expect(store.getState().status).toBe("awaiting_accept");
    const before = store.getState().rows.transcript?.value as {
      messages: unknown[];
    };
    expect(before.messages).toHaveLength(2);

    store.acceptBaseline();
    expect(store.getState().status).toBe("live");
    expect(store.getState().cursor).toBe(6);
    const after = store.getState().rows.transcript?.value as {
      messages: unknown[];
    };
    expect(after.messages).toHaveLength(1);
  });

  it("rejects an accept that does not match the baseline", () => {
    const store = new ProjectionStore("s1");
    store.proposeBaseline(makeSnapshot({ seq: 4 }));
    expect(() => store.acceptBaseline(1, 5)).toThrow(ProtocolViolation);
    expect(store.acceptBaseline(1, 4)).toBeUndefined();
  });

  it("rejects a baseline that is behind the cursor", () => {
    const store = liveStore();
    store.applyItem(
      makeItem(5, [
        {
          key: "transcript",
          value: { messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi"), assistantEntry(5, "newer")] },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ]),
    );
    store.proposeBaseline(
      makeSnapshot({ seq: 4, messages: [assistantEntry(3, "older")] }),
    );
    expect(() => store.acceptBaseline()).toThrow(/behind the cursor/);
    expect(store.getState().cursor).toBe(5);
    const transcript = store.getState().rows.transcript?.value as {
      messages: unknown[];
    };
    expect(transcript.messages).toHaveLength(3);
  });

  it("accepts a rewound baseline after a resync and replaces rows", () => {
    const store = liveStore();
    store.applyItem(
      makeItem(5, [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              assistantEntry(5, "newer"),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ]),
    );
    store.markResync();
    expect(store.getState().status).toBe("reconnecting");
    store.proposeBaseline(
      makeSnapshot({ generation: 2, seq: 2, messages: [assistantEntry(2, "rewound")] }),
    );
    store.acceptBaseline();
    const state = store.getState();
    expect(state.status).toBe("live");
    expect(state.cursor).toBe(2);
    expect(state.generation).toBe(2);
    const transcript = state.rows.transcript?.value as { messages: unknown[] };
    expect(transcript.messages).toHaveLength(1);
  });
});

describe("ProjectionStore items", () => {
  it("applies contiguous seqs atomically and ignores replays", () => {
    const store = liveStore();
    const updates: number[] = [];
    store.subscribe(() => updates.push(store.getState().cursor));
    const patches = [
      {
        key: "transcript",
        value: { messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi"), userEntry(5, "again")] },
        stateVersion: 2,
        viewSchema: "transcript.v2",
      },
      {
        key: "sessionList",
        value: {
          id: "s1",
          title: "T",
          user_message_count: 2,
          assistant_message_count: 1,
          tool_result_count: 0,
          message_count: 3,
          active_turn: 0,
          status: "idle",
          updated_at: 5,
        },
      },
    ];
    expect(store.applyItem(makeItem(5, patches))).toBe("applied");
    expect(updates).toEqual([5]);
    expect(store.applyItem(makeItem(5, patches))).toBe("ignored");
    expect(store.applyItem(makeItem(4, patches))).toBe("ignored");
    expect(store.getState().cursor).toBe(5);
  });

  it("reports a gap without applying anything", () => {
    const store = liveStore();
    const result = store.applyItem(
      makeItem(6, [
        { key: "transcript", value: { messages: [] }, stateVersion: 2 },
      ]),
    );
    expect(result).toBe("gap");
    expect(store.getState().cursor).toBe(4);
    const transcript = store.getState().rows.transcript?.value as {
      messages: unknown[];
    };
    expect(transcript.messages).toHaveLength(2);
  });

  it("ignores items while the carrier is reconnecting", () => {
    const store = liveStore();
    store.markReconnecting();
    expect(store.applyItem(makeItem(5, []))).toBe("ignored");
    expect(store.getState().cursor).toBe(4);
  });

  it("rejects a baseline after a terminal state", () => {
    const store = liveStore();
    store.fail("boom");
    expect(() =>
      store.proposeBaseline(makeSnapshot({ seq: 6 })),
    ).toThrow(/terminal state/);
  });

  it("ignores older generations and rejects newer ones", () => {
    const store = liveStore();
    expect(
      store.applyItem(makeItem(5, [], { generation: 0 })),
    ).toBe("ignored");
    expect(() =>
      store.applyItem(makeItem(5, [], { generation: 2 })),
    ).toThrow(ProtocolViolation);
  });
});

describe("ProjectionStore repair", () => {
  it("requires a repair page that covers every applied key", () => {
    const store = liveStore();
    store.markRepairing();
    expect(() =>
      store.applyRepair(
        makeItem(6, [
          {
            key: "transcript",
            value: { messages: [] },
            stateVersion: 2,
            viewSchema: "transcript.v2",
          },
        ], { repair: true }),
      ),
    ).toThrow(/does not cover applied projections/);
    expect(store.getState().cursor).toBe(4);
    expect(store.getState().repairs).toBe(0);
  });

  it("advances the cursor and returns to live on a full page", () => {
    const store = liveStore();
    store.markRepairing();
    store.applyRepair(
      makeItem(
        6,
        [
          {
            key: "transcript",
            value: { messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi"), userEntry(6, "repaired")] },
            stateVersion: 2,
            viewSchema: "transcript.v2",
          },
          {
            key: "sessionList",
            value: {
              id: "s1",
              title: "T",
              user_message_count: 2,
              assistant_message_count: 1,
              tool_result_count: 0,
              message_count: 3,
              active_turn: 0,
              status: "idle",
              updated_at: 6,
            },
          },
          { key: "activeTurn", value: null },
          { key: "latestTurn", value: null },
          { key: "pendingAsk", value: null },
        ],
        { repair: true },
      ),
    );
    const state = store.getState();
    expect(state.status).toBe("live");
    expect(state.cursor).toBe(6);
    expect(state.repairs).toBe(1);
    expect(
      (state.rows.transcript?.value as { messages: unknown[] }).messages,
    ).toHaveLength(3);
  });

  it("keeps the text-fallback watermark when a repair page replays the transcript", () => {
    const store = liveStore();
    store.addPending("c1", "hi");
    store.addPending("c2", "hi");
    const transcript = {
      key: "transcript",
      value: {
        messages: [
          userEntry(1, "hello", "u1"),
          assistantEntry(2, "hi"),
          userEntry(5, "hi"),
        ],
      },
      stateVersion: 2,
      viewSchema: "transcript.v2",
    };
    store.applyItem(makeItem(5, [transcript]));
    expect(
      store.getState().pending.map((item) => item.clientMessageId),
    ).toEqual(["c2"]);

    store.markRepairing();
    store.applyRepair(
      makeItem(
        5,
        [
          transcript,
          {
            key: "sessionList",
            value: {
              id: "s1",
              title: "T",
              user_message_count: 2,
              assistant_message_count: 1,
              tool_result_count: 0,
              message_count: 3,
              active_turn: 0,
              status: "idle",
              updated_at: 5,
            },
          },
          { key: "activeTurn", value: null },
          { key: "latestTurn", value: null },
          { key: "pendingAsk", value: null },
        ],
        { repair: true },
      ),
    );
    // The repair page replays the same u5(seq5) that c1 already consumed via
    // text fallback; it must not retire c2 again.
    expect(
      store.getState().pending.map((item) => item.clientMessageId),
    ).toEqual(["c2"]);

    // Only a genuinely new id-less entry (seq6) claims the remaining echo.
    store.applyItem(
      makeItem(6, [
        {
          ...transcript,
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              userEntry(5, "hi"),
              userEntry(6, "hi"),
            ],
          },
        },
      ]),
    );
    expect(store.getState().pending).toEqual([]);
  });
});

describe("ProjectionStore optimistic submissions", () => {
  it("retires a pending echo when the durable message arrives", () => {
    const store = liveStore();
    store.addPending("c1", "draft");
    expect(store.getState().pending).toEqual([
      { clientMessageId: "c1", text: "draft", state: "sending", afterSeq: 4 },
    ]);
    store.applyItem(
      makeItem(5, [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              userEntry(5, "draft", "c1"),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ]),
    );
    expect(store.getState().pending).toEqual([]);
  });

  it("marks a rejected submission without adding a durable message", () => {
    const store = liveStore();
    store.addPending("c2", "nope");
    store.markFailed("c2", "denied");
    expect(store.getState().pending[0].state).toBe("failed");
    const transcript = store.getState().rows.transcript?.value as {
      messages: unknown[];
    };
    expect(transcript.messages).toHaveLength(2);
  });

  it("reconciles pending echoes against a reconnect baseline", () => {
    const store = liveStore();
    store.addPending("c3", "was accepted");
    store.proposeBaseline(
      makeSnapshot({
        seq: 8,
        messages: [
          userEntry(1, "hello", "u1"),
          assistantEntry(2, "hi"),
          userEntry(7, "was accepted", "c3"),
          assistantEntry(8, "done"),
        ],
      }),
    );
    store.acceptBaseline();
    expect(store.getState().pending).toEqual([]);
  });

  it("retires an echo by text when the server did not echo the client id", () => {
    const store = liveStore();
    store.addPending("c4", "same text no id");
    store.applyItem(
      makeItem(5, [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              userEntry(5, "same text no id"),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ]),
    );
    expect(store.getState().pending).toEqual([]);
  });

  it("does not retire an echo against an older durable message with the same text", () => {
    const store = liveStore();
    store.addPending("c5", "hello");
    store.applyItem(
      makeItem(5, [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              assistantEntry(5, "still thinking"),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ]),
    );
    const pending = store.getState().pending;
    expect(pending).toHaveLength(1);
    expect(pending[0].clientMessageId).toBe("c5");
  });

  it("warns explicitly and keeps echoes when the transcript view is malformed", () => {
    const store = liveStore();
    store.addPending("c6", "kept");
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      store.applyItem(
        makeItem(5, [
          {
            key: "transcript",
            value: { messages: "not-an-array" },
            stateVersion: 2,
            viewSchema: "transcript.v2",
          },
        ]),
      );
      expect(warn).toHaveBeenCalledTimes(1);
      expect(String(warn.mock.calls[0][0])).toContain("transcript view is malformed");
      expect(store.getState().pending).toHaveLength(1);
    } finally {
      warn.mockRestore();
    }
  });

  it("stays quiet while no transcript projection has arrived yet", () => {
    const store = new ProjectionStore("s1");
    const baseline = decodeServerFrame({
      type: "open",
      streamId: "st1",
      generation: 1,
      seq: 0,
      snapshot: {
        contractVersion: 1,
        sessionId: "s1",
        seq: 0,
        header: {},
        projections: {},
      },
    });
    if (baseline.type !== "open") throw new Error("expected open frame");
    store.proposeBaseline(baseline);
    store.acceptBaseline();
    store.addPending("c7", "waiting");
    const warn = vi.spyOn(console, "warn").mockImplementation(() => {});
    try {
      store.applyItem(makeItem(1, []));
      expect(warn).not.toHaveBeenCalled();
      expect(store.getState().pending).toHaveLength(1);
    } finally {
      warn.mockRestore();
    }
  });
});

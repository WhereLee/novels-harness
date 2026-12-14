import { describe, expect, it } from "vitest";
import { ProjectionStore } from "./store";
import {
  activeTurn,
  assistantDraft,
  conversation,
  jobCatalogEntries,
  jobCatalogSignature,
  jobRowKillable,
  jobRowObservable,
  mergeJobRows,
  pendingAsk,
  reasoningOfMessage,
  renderWindow,
  sessionSummary,
  textOfMessage,
} from "./views";
import { assistantEntry, makeItem, makeSnapshot, userEntry } from "./testing";

function storeWith(options: {
  messages?: Parameters<typeof makeSnapshot>[0]["messages"];
  activeText?: string | null;
  ask?: { question: string; options?: string[] } | null;
}): ProjectionStore {
  const store = new ProjectionStore("s1");
  store.proposeBaseline(
    makeSnapshot({
      seq: 4,
      messages: options.messages ?? [userEntry(1, "hello", "u1"), assistantEntry(2, "hi")],
      activeText: options.activeText ?? null,
      ask: options.ask ?? null,
    }),
  );
  store.acceptBaseline();
  return store;
}

describe("conversation view", () => {
  it("maps durable transcript entries with stable ids", () => {
    const store = storeWith({});
    const messages = conversation(store.getState());
    expect(messages).toHaveLength(2);
    expect(messages[0]).toMatchObject({
      id: "seq:1",
      role: "user",
      text: "hello",
      clientMessageId: "u1",
    });
    expect(messages[1].role).toBe("assistant");
  });

  it("shows a pending echo immediately and retires it on the durable message", () => {
    const store = storeWith({});
    store.addPending("c1", "typed");
    let messages = conversation(store.getState());
    expect(messages).toHaveLength(3);
    expect(messages[2]).toMatchObject({
      id: "pending:c1",
      role: "user",
      text: "typed",
      pending: true,
    });

    store.applyItem({
      type: "item",
      streamId: "st1",
      generation: 1,
      seq: 5,
      patches: [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              userEntry(5, "typed", "c1"),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ],
    });
    messages = conversation(store.getState());
    expect(messages).toHaveLength(3);
    expect(messages.filter((message) => message.text === "typed")).toHaveLength(1);
    expect(messages[2].pending).toBeUndefined();
  });

  it("keeps two tabs independent stores consistent for the same seq", () => {
    const storeA = storeWith({});
    const storeB = storeWith({});
    storeA.addPending("x", "hello");
    storeA.applyItem({
      type: "item",
      streamId: "st1",
      generation: 1,
      seq: 5,
      patches: [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              userEntry(5, "hello", "x"),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ],
    });
    storeB.applyItem({
      type: "item",
      streamId: "st1",
      generation: 1,
      seq: 5,
      patches: [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              userEntry(5, "hello", "x"),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ],
    });
    expect(conversation(storeA.getState())).toHaveLength(3);
    expect(conversation(storeB.getState())).toHaveLength(3);
    expect(storeA.getState().cursor).toBe(5);
    expect(storeB.getState().cursor).toBe(5);
    expect(
      conversation(storeA.getState()).map((message) => message.id),
    ).toEqual(conversation(storeB.getState()).map((message) => message.id));
  });

  it("keeps an in-flight echo when only an older message shares its text", () => {
    const store = storeWith({
      messages: [userEntry(1, "hello", "u1"), assistantEntry(2, "hi")],
    });
    store.addPending("c10", "hello");
    store.applyItem(
      makeItem(5, [
        {
          key: "transcript",
          value: {
            messages: [
              userEntry(1, "hello", "u1"),
              assistantEntry(2, "hi"),
              assistantEntry(5, "a late answer"),
            ],
          },
          stateVersion: 2,
          viewSchema: "transcript.v2",
        },
      ]),
    );
    const messages = conversation(store.getState());
    expect(messages.filter((message) => message.pending)).toHaveLength(1);
    expect(messages.filter((message) => message.text === "hello")).toHaveLength(2);
  });

  it("gives duplicate transcript seqs distinct render ids", () => {
    const store = storeWith({
      messages: [
        userEntry(1, "hello", "u1"),
        assistantEntry(1, "same seq entry"),
      ],
    });
    const ids = conversation(store.getState()).map((message) => message.id);
    expect(new Set(ids).size).toBe(ids.length);
    expect(ids[0]).toBe("seq:1");
    expect(ids[1]).toBe("seq:1#2");
  });
});

describe("assistant draft view", () => {
  it("shows transient text that is not yet durable", () => {
    const store = storeWith({ activeText: "typing" });
    expect(assistantDraft(store.getState())?.text).toBe("typing");
  });

  it("suppresses text already present on the last durable assistant entry", () => {
    const store = storeWith({ activeText: "hi" });
    expect(assistantDraft(store.getState())).toBeNull();
  });

  it("shows the draft when the last durable entry is not that assistant", () => {
    const store = storeWith({
      messages: [
        assistantEntry(1, "hi"),
        userEntry(2, "next question", "u2"),
      ],
      activeText: "hi",
    });
    expect(assistantDraft(store.getState())?.text).toBe("hi");
  });

  it("returns null without an active turn", () => {
    const store = storeWith({});
    expect(assistantDraft(store.getState())).toBeNull();
    expect(activeTurn(store.getState())).toBeNull();
  });
});

describe("projection views", () => {
  it("exposes the session summary and pending ask", () => {
    const store = storeWith({
      ask: { question: "继续吗？", options: ["继续", "先停"] },
    });
    expect(sessionSummary(store.getState())).toMatchObject({
      id: "s1",
      message_count: 2,
    });
    expect(pendingAsk(store.getState())).toEqual({
      question: "继续吗？",
      options: ["继续", "先停"],
    });
  });

  it("bounds the rendered window but not the store", () => {
    const messages = Array.from({ length: 250 }, (_, index) => ({
      id: `seq:${index + 1}`,
      role: "user",
      text: `m${index}`,
    }));
    const windowed = renderWindow(messages, 200);
    expect(windowed.visible).toHaveLength(200);
    expect(windowed.hidden).toBe(50);
    expect(windowed.visible[0].id).toBe("seq:51");
    expect(windowed.visible[199].id).toBe("seq:250");
    expect(renderWindow(messages.slice(0, 3)).hidden).toBe(0);
  });

  it("joins text blocks only", () => {
    expect(
      textOfMessage({
        content: [
          { type: "reasoning", text: "thinking" },
          { type: "text", text: "answer" },
          { type: "text", text: " body" },
        ],
      }),
    ).toBe("answer body");
  });

  it("joins reasoning blocks only", () => {
    expect(
      reasoningOfMessage({
        content: [
          { type: "reasoning", text: "先想" },
          { type: "text", text: "answer" },
          { type: "reasoning", text: "再想" },
        ],
      }),
    ).toBe("先想再想");
  });
});

describe("job catalog view", () => {
  const durable = [
    {
      jobId: "stats-1",
      kind: "stats",
      label: "count chapter 3",
      startedAt: 1,
      status: "running",
    },
    {
      jobId: "stats-2",
      kind: "stats",
      label: "count chapter 4",
      startedAt: 2,
      status: "failed",
      finishedAt: 9,
      cause: "teardown",
      detail: "orphaned: process restart",
      producerReported: false,
    },
  ];

  it("shows durable rows until the live roster arrives", () => {
    const rows = mergeJobRows(durable, null);
    expect(rows).toHaveLength(2);
    expect(rows[0]).toMatchObject({ id: "stats-1", source: "durable", status: "running" });
    expect(rows[1]).toMatchObject({
      id: "stats-2",
      source: "durable",
      cause: "teardown",
      detail: "orphaned: process restart",
    });
  });

  it("prefers live rows and keeps durable-only history", () => {
    const rows = mergeJobRows(durable, {
      jobs: [
        {
          id: "stats-1",
          kind: "stats",
          label: "count chapter 3",
          status: "completed",
          startedAt: 1,
          source: "live",
          output: { total: 10, earliest: 0 },
        },
      ],
    });
    expect(rows).toHaveLength(2);
    expect(rows[0]).toMatchObject({
      id: "stats-1",
      source: "live",
      status: "completed",
      output: { total: 10, earliest: 0 },
    });
    expect(rows[1].id).toBe("stats-2");
  });

  it("builds a signature over job lifecycle", () => {
    const store = new ProjectionStore("s1");
    store.proposeBaseline(makeSnapshot({ seq: 4 }));
    store.acceptBaseline();
    store.applyItem(
      makeItem(5, [
        {
          key: "jobCatalog",
          stateVersion: 1,
          viewSchema: "jobCatalog.v1",
          value: { jobs: durable },
        },
      ]),
    );
    const entries = jobCatalogEntries(store.getState());
    expect(entries).toHaveLength(2);
    expect(jobCatalogSignature(entries)).toBe(
      "stats-1:running,stats-2:failed",
    );
  });
});


describe("job row capabilities", () => {
  const liveRunning = {
    id: "a",
    kind: "stats",
    label: "x",
    status: "running",
    startedAt: 1,
    source: "live" as const,
    output: { total: 0, earliest: 0 },
  };
  const liveSettled = {
    ...liveRunning,
    id: "b",
    status: "completed",
    output: { total: 10, earliest: 0 },
  };
  const durableRunning = {
    ...liveRunning,
    id: "c",
    source: "durable" as const,
    output: undefined,
  };

  it("offers output and kill only for live rows", () => {
    expect(jobRowObservable(liveRunning)).toBe(true);
    expect(jobRowObservable(liveSettled)).toBe(true);
    expect(jobRowObservable(durableRunning)).toBe(false);
    expect(jobRowKillable(liveRunning)).toBe(true);
    expect(jobRowKillable(liveSettled)).toBe(false);
    expect(jobRowKillable(durableRunning)).toBe(false);
  });

  it("does not offer output to a live row with nothing retained", () => {
    const empty = {
      ...liveRunning,
      status: "completed",
      output: { total: 0, earliest: 0 },
    };
    expect(jobRowObservable(empty)).toBe(false);
  });
});

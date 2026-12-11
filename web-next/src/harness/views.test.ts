import { describe, expect, it } from "vitest";
import { ProjectionStore } from "./store";
import {
  activeTurn,
  assistantDraft,
  conversation,
  pendingAsk,
  renderWindow,
  sessionSummary,
  textOfMessage,
} from "./views";
import { assistantEntry, makeSnapshot, userEntry } from "./testing";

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
});

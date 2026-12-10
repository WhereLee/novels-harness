import { describe, expect, it } from "vitest";
import type { SessionProjectionView } from "../types";
import {
  initialSessionState,
  isStreaming,
  sessionReducer,
} from "./sessionStore";

function view(overrides: Partial<SessionProjectionView> = {}): SessionProjectionView {
  return {
    session: { id: "s1", created_at: 1, book_id: "b1", title: "新对话" },
    seq: 4,
    book: {
      id: "b1",
      title: "书",
      author: "",
      status: "ready",
      error: "",
      source_file: "",
      encoding: "utf-8",
      chapter_count: 1,
      char_count: 1,
      created_at: "",
      updated_at: "",
      profile_version: 1,
    },
    projections: {
      transcript: {
        messages: [
          {
            id: "m1",
            seq: 1,
            role: "user",
            content: "问",
            turn_id: "t1",
          },
          {
            id: "m2",
            seq: 2,
            role: "assistant",
            content: "答",
            turn_id: "t1",
            status: "ok",
            citations: [{ chapter: 1, title: "一", line: 2, text: "原文" }],
            elapsed_ms: 900,
          },
        ],
      },
      sessionList: {
        id: "s1",
        book_id: "b1",
        title: "问",
        message_count: 2,
        answered_count: 1,
        active_turn_id: "",
        active_question: "",
        active_started_at: 0,
        pending_ask: null,
        status: "ok",
        updated_at: 2,
      },
      activeTurn: null,
      latestTurn: {
        turn_id: "t1",
        question: "问",
        status: "ok",
        status_text: "在翻书",
        text: "答",
        reasoning: "",
        process: [],
        elapsed_ms: 900,
        last_event_seq: 2,
        started_at: 1,
      },
      pendingAsk: null,
    },
    ...overrides,
  };
}

describe("sessionStore", () => {
  it("hydrates transcript and metadata from a projection snapshot", () => {
    const state = sessionReducer(initialSessionState(), {
      type: "hydrate",
      view: view(),
    });
    expect(state.transcript.map((message) => message.content)).toEqual([
      "问",
      "答",
    ]);
    expect(state.transcript[1]?.citations).toHaveLength(1);
    expect(state.sessionRow?.answered_count).toBe(1);
    expect(state.projectionSeq).toBe(4);
  });

  it("ignores a stale snapshot for the same session", () => {
    const fresh = sessionReducer(initialSessionState(), {
      type: "hydrate",
      view: view(),
    });
    const stale = sessionReducer(fresh, {
      type: "hydrate",
      view: view({ seq: 2 }),
    });
    expect(stale).toBe(fresh);
  });

  it("streams into the active turn and commits on done", () => {
    let state = sessionReducer(initialSessionState(), {
      type: "turn_started",
      sessionId: "s1",
      turnId: "t2",
      question: "新问题",
    });
    expect(isStreaming(state)).toBe(true);
    state = sessionReducer(state, { type: "stream_delta", text: "半句" });
    state = sessionReducer(state, {
      type: "stream_process",
      step: {
        id: "p1",
        kind: "thinking",
        label: "在翻书",
        status: "running",
      },
    });
    state = sessionReducer(state, {
      type: "turn_done",
      turnId: "t2",
      question: "新问题",
      payload: {
        answer: "完整回答",
        status: "ok",
        elapsed_ms: 1000,
        usage: {},
        ask: null,
        citations: [],
      },
    });
    expect(isStreaming(state)).toBe(false);
    expect(state.transcript.map((message) => message.content)).toEqual([
      "新问题",
      "完整回答",
    ]);
    expect(state.transcript[1]?.id).toBe("a-t2");
  });

  it("commits a cancelled turn with a continuation prompt", () => {
    let state = sessionReducer(initialSessionState(), {
      type: "turn_started",
      sessionId: "s1",
      turnId: "t3",
      question: "继续讲",
    });
    state = sessionReducer(state, {
      type: "turn_cancelled",
      turnId: "t3",
      question: "继续讲",
      text: "先说到这里",
    });
    expect(state.transcript.at(-1)?.content).toContain("已停止");
    expect(state.stoppedQuestion).toBe("继续讲");
    expect(state.retryQuestion).toBe("");
  });

  it("keeps an ask turn as a card without a duplicate answer", () => {
    let state = sessionReducer(initialSessionState(), {
      type: "turn_started",
      sessionId: "s1",
      turnId: "t4",
      question: "我想聊一个人",
    });
    state = sessionReducer(state, {
      type: "turn_done",
      turnId: "t4",
      question: "我想聊一个人",
      payload: {
        answer: "",
        status: "ask",
        elapsed_ms: 10,
        usage: {},
        ask: { question: "聊谁？", options: ["郭靖"] },
        citations: [],
      },
    });
    expect(state.pendingAsk?.question).toBe("聊谁？");
    expect(state.transcript).toHaveLength(1);
    expect(state.transcript[0]?.role).toBe("user");
  });

  it("skips ask assistant messages when hydrating", () => {
    const state = sessionReducer(initialSessionState(), {
      type: "hydrate",
      view: view({
        seq: 5,
        projections: {
          ...view().projections,
          transcript: {
            messages: [
              {
                id: "m1",
                seq: 1,
                role: "user",
                content: "问",
                turn_id: "t1",
              },
              {
                id: "m2",
                seq: 2,
                role: "assistant",
                content: "聊谁？",
                turn_id: "t1",
                status: "ask",
                ask: { question: "聊谁？" },
              },
            ],
          },
          pendingAsk: { question: "聊谁？" },
        },
      }),
    });
    expect(state.transcript).toHaveLength(1);
    expect(state.pendingAsk?.question).toBe("聊谁？");
  });

  it("hydrates a running active turn for reattach", () => {
    const state = sessionReducer(initialSessionState(), {
      type: "hydrate",
      view: view({
        projections: {
          ...view().projections,
          activeTurn: {
            turn_id: "t9",
            question: "还在吗",
            status: "running",
            status_text: "在翻书",
            text: "一半",
            reasoning: "",
            process: [],
            elapsed_ms: 5000,
            last_event_seq: 7,
            started_at: 100,
          },
        },
      }),
    });
    expect(isStreaming(state)).toBe(true);
    expect(state.active?.text).toBe("一半");
    expect(state.active?.lastEventSeq).toBe(7);
  });
});

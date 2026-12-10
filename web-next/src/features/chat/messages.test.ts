import { describe, expect, it } from "vitest";
import type { SessionDetail } from "../../api";
import { turnsToMessages } from "./messages";

function turn(overrides: Partial<SessionDetail["turns"][number]>) {
  return {
    question: "q",
    answer: "a",
    status: "ok",
    ask: null,
    citations: [],
    ...overrides,
  } as SessionDetail["turns"][number];
}

describe("turnsToMessages", () => {
  it("drops a failed attempt that was immediately retried", () => {
    const messages = turnsToMessages([
      turn({ question: "same", answer: "", status: "failed" }),
      turn({ question: "same", answer: "ok", status: "ok" }),
    ]);
    expect(messages.map((message) => message.role)).toEqual([
      "user",
      "assistant",
    ]);
    expect(messages[0]?.content).toBe("same");
    expect(messages[1]?.content).toBe("ok");
  });

  it("keeps a standalone failed turn as a visible assistant error", () => {
    const messages = turnsToMessages([
      turn({ question: "failed", answer: "", status: "failed" }),
      turn({ question: "next", answer: "fine", status: "ok" }),
    ]);
    expect(messages[1]?.role).toBe("assistant");
    expect(messages[1]?.content).toBe("（这次没有答完）");
    expect(messages[1]?.status).toBe("failed");
  });

  it("keeps a cancelled turn and its citations", () => {    const messages = turnsToMessages([
      turn({
        question: "stop",
        answer: "（已停止）",
        status: "cancelled",
        citations: [
          {
            chapter: 1,
            title: "第1章",
            line: 1,
            text: "原文",
            kind: "quoted",
          },
        ],
      }),
    ]);
    expect(messages).toHaveLength(2);
    expect(messages[1]?.status).toBe("cancelled");
    expect(messages[1]?.citations).toHaveLength(1);
  });

  it("keeps an interrupted turn as a visible assistant message", () => {
    const messages = turnsToMessages([
      turn({
        question: "半轮",
        answer: "写到一半",
        status: "interrupted",
        error: "上一轮在服务重启时中断",
      }),
    ]);
    expect(messages).toHaveLength(2);
    expect(messages[1]?.status).toBe("interrupted");
    expect(messages[1]?.content).toBe("写到一半");
    expect(messages[1]?.errorDetail).toBe("上一轮在服务重启时中断");
  });
});

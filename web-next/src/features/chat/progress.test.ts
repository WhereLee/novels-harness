import { describe, expect, it } from "vitest";
import type { TranscriptEntry } from "../../harness/contract";
import { describeTool, stepsByTurn } from "./progress";

function assistantCall(
  turn: number,
  id: string,
  name: string,
  args: string,
): TranscriptEntry {
  return {
    seq: 2,
    turn,
    type: "assistant/message",
    message: {
      role: "assistant",
      content: [{ type: "tool-call", id, name, arguments: args }],
    },
  };
}

function resultEntry(seq: number, id: string): TranscriptEntry {
  return {
    seq,
    type: "tool/result",
    message: {
      role: "tool",
      toolCallId: id,
      content: [{ type: "text", text: "" }],
    },
  };
}

describe("describeTool", () => {
  it("labels book tools with truncated details", () => {
    expect(describeTool("search_text", '{"pattern":"一灯用一阳指"}')).toEqual({
      label: "检索原文",
      detail: "「一灯用一阳指」",
    });
    expect(
      describeTool("search_text", '{"pattern":"铜铃","chapter":2}'),
    ).toEqual({ label: "检索原文", detail: "「铜铃」 · 第 2 章" });
    expect(
      describeTool("read_chapter", '{"chapter":3,"start":10,"end":20}'),
    ).toEqual({ label: "读原文", detail: "第 3 章 · 10–20 行" });
    expect(describeTool("read_chapter", '{"chapter":2}')).toEqual({
      label: "读原文",
      detail: "第 2 章",
    });
    expect(describeTool("web_search", '{"query":"陆三弦"}')).toEqual({
      label: "联网检索",
      detail: "「陆三弦」",
    });
    expect(describeTool("ask_user", '{"question":"你想聊谁？"}')).toEqual({
      label: "向你确认",
      detail: "「你想聊谁？」",
    });
    expect(describeTool("unknown_tool", "{}")).toEqual({
      label: "unknown_tool",
      detail: "",
    });
    expect(describeTool("search_text", "not-json")).toEqual({
      label: "检索原文",
      detail: "",
    });
  });

  it("truncates long details", () => {
    const query = "很".repeat(40);
    expect(
      describeTool("search_text", JSON.stringify({ query })).detail,
    ).toBe(`「${"很".repeat(24)}…」`);
  });
});

describe("stepsByTurn", () => {
  it("groups calls by turn and marks settled calls done", () => {
    const map = stepsByTurn([
      assistantCall(2, "c1", "search_text", '{"query":"a"}'),
      assistantCall(2, "c2", "read_chapter", '{"chapter":1}'),
      resultEntry(5, "c1"),
    ]);
    expect(
      map.get(2)?.map((step) => [step.id, step.status]),
    ).toEqual([
      ["c1", "done"],
      ["c2", "running"],
    ]);
    expect(map.get(1)).toBeUndefined();
  });
});

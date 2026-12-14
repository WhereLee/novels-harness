import { renderToStaticMarkup } from "react-dom/server";
import { describe, expect, it } from "vitest";
import type { ChatMessage, Citation } from "../../types";
import { MessageRow } from "./MessageRow";

function assistant(overrides: Partial<ChatMessage> = {}): ChatMessage {
  return {
    role: "assistant",
    content: "正文",
    status: "completed",
    observedSpans: 1,
    ...overrides,
  };
}

function render(message: ChatMessage): string {
  return renderToStaticMarkup(
    <MessageRow message={message} onCitations={() => {}} />,
  );
}

function count(haystack: string, needle: string): number {
  return haystack.split(needle).length - 1;
}

function quoted(index: number): Citation {
  return {
    chapter: 1,
    title: "第一章",
    line: index,
    text: `原文 ${index}`,
    kind: "quoted",
  };
}

describe("MessageRow stopped and failed notes", () => {
  it("shows the stopped note from structured status", () => {
    const html = render(assistant({ status: "cancelled", content: "先说到这里" }));
    expect(count(html, "这次已停止。")).toBe(1);
  });

  it("no longer lets answer text suppress the stopped note", () => {
    const html = render(
      assistant({ status: "cancelled", content: "先说到这里（已停止" }),
    );
    expect(count(html, "这次已停止。")).toBe(1);
  });

  it("does not treat the stop wording in normal text as state", () => {
    const html = render(
      assistant({ status: "completed", content: "书里写着（已停止）三个字" }),
    );
    expect(html).not.toContain("这次已停止。");
  });

  it("shows the failure note with the error detail", () => {
    const html = render(
      assistant({ status: "failed", errorDetail: "model timeout" }),
    );
    expect(html).toContain("这次没有答好。");
    expect(html).toContain("model timeout");
  });
});

describe("MessageRow citation expansion", () => {
  it("offers the full citation list when the reader cap truncates it", () => {
    const citations = [1, 2, 3, 4, 5].map(quoted);
    const html = render(assistant({ citations }));
    expect(html).toContain("引用 3 处");
    expect(html).toContain("查看全部 5 处引用");
  });

  it("offers no expansion when every citation fits", () => {
    const html = render(assistant({ citations: [quoted(1), quoted(2)] }));
    expect(html).toContain("引用 2 处");
    expect(html).not.toContain("查看全部");
  });

  it("keeps non-quoted citations reachable through the expansion link", () => {
    const citations: Citation[] = [
      quoted(1),
      { chapter: 1, title: "第一章", line: 9, text: "提到的段落", kind: "referenced" },
    ];
    const html = render(assistant({ citations }));
    expect(html).toContain("引用 1 处");
    expect(html).toContain("查看全部 2 处引用");
  });

  it("offers no citations for a stale-corpus answer", () => {
    const html = render(assistant({ citations: [quoted(1)], staleCorpus: true }));
    expect(html).not.toContain("查看全部");
    expect(html).not.toContain("引用 1 处");
    expect(html).toContain("这条回答基于旧正文");
  });
});

import { describe, expect, it } from "vitest";
import type { SessionSummary } from "../../types";
import { groupSessions, visibleSessions } from "./sessions";

function session(overrides: Partial<SessionSummary> = {}): SessionSummary {
  return {
    id: "s1",
    book_id: "b1",
    title: "会话",
    created_at: "2026-01-01T00:00:00Z",
    updated_at: "2026-01-01T00:00:00Z",
    pending_ask: null,
    message_count: 0,
    answered_count: 0,
    turn_count: 0,
    active_turn_id: "",
    ...overrides,
  };
}

describe("visibleSessions", () => {
  it("keeps sessions without any answer so their delete entry stays reachable", () => {
    const empty = session({ id: "empty", title: "空会话" });
    const answered = session({
      id: "answered",
      title: "有答复",
      answered_count: 2,
      message_count: 2,
      turn_count: 1,
    });
    const visible = visibleSessions([empty, answered], "");
    expect(visible.map((item) => item.id)).toEqual(
      expect.arrayContaining(["empty", "answered"]),
    );
    expect(visible).toHaveLength(2);
  });

  it("filters only by the search query", () => {
    const sessions = [
      session({ id: "a", title: "射雕人物" }),
      session({ id: "b", title: "神雕情节" }),
    ];
    expect(visibleSessions(sessions, " 射雕 ").map((item) => item.id)).toEqual([
      "a",
    ]);
    expect(visibleSessions(sessions, "没这个")).toEqual([]);
  });

  it("sorts newest first", () => {
    const older = session({ id: "old", updated_at: "2026-01-01T00:00:00Z" });
    const newer = session({ id: "new", updated_at: "2026-02-01T00:00:00Z" });
    expect(visibleSessions([older, newer], "").map((item) => item.id)).toEqual([
      "new",
      "old",
    ]);
  });
});

describe("groupSessions", () => {
  it("drops empty groups and keeps the fixed group order", () => {
    const groups = groupSessions([
      session({ id: "today", updated_at: new Date().toISOString() }),
      session({ id: "ancient", updated_at: "2020-01-01T00:00:00Z" }),
    ]);
    expect(groups.map(([label]) => label)).toEqual(["今天", "更早"]);
    expect(groups[0][1].map((item) => item.id)).toEqual(["today"]);
    expect(groups[1][1].map((item) => item.id)).toEqual(["ancient"]);
  });
});

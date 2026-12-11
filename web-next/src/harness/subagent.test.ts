import { describe, expect, it, vi } from "vitest";
import type { ProjectionState } from "./store";
import {
  mergeSubagentRows,
  subagentChildren,
  subagentRunView,
} from "./views";
import {
  SubagentApiError,
  fetchSubagents,
  interruptSubagent,
  sendSubagentMessage,
} from "./subagentApi";
import type { SubagentCatalogEntry, SubagentRunView } from "./contract";

function stateWith(rows: Record<string, unknown>): ProjectionState {
  return {
    rows: Object.fromEntries(
      Object.entries(rows).map(([key, value]) => [
        key,
        { key, stateVersion: 1, viewSchema: `${key}.v1`, value },
      ]),
    ),
  } as unknown as ProjectionState;
}

const children: SubagentCatalogEntry[] = [
  { childId: "c1", name: "researcher", label: "研究", mode: "continuable", createdAt: 1 },
  { childId: "c2", name: "scribe", label: "", mode: "continuable", createdAt: 2 },
];

describe("subagent projections", () => {
  it("reads catalog children and run state", () => {
    const run: SubagentRunView = {
      name: null,
      runId: "r1",
      status: "completed",
      provider: "spawn",
      parentSessionId: "root",
      startedAt: 1,
      endedAt: 2,
      stopReason: "completed",
      lastAssistantMessage: null,
      diagnostic: null,
      interrupted: false,
    };
    const state = stateWith({
      subagentCatalog: { children },
      subagentRun: run,
    });
    expect(subagentChildren(state)).toEqual(children);
    expect(subagentRunView(state)?.stopReason).toBe("completed");
    expect(subagentChildren(stateWith({}))).toEqual([]);
    expect(subagentRunView(stateWith({}))).toBeNull();
  });

  it("merges live list status onto catalog rows", () => {
    const rows = mergeSubagentRows(children, {
      agents: [
        {
          childId: "c1",
          status: "running",
          stopReason: null,
        },
        {
          childId: "c2",
          status: "inactive",
          stopReason: "aborted",
        },
      ],
    } as never);
    expect(rows[0]).toMatchObject({ name: "researcher", status: "running" });
    expect(rows[1]).toMatchObject({ name: "scribe", status: "inactive", stopReason: "aborted" });
    expect(mergeSubagentRows(children, null).map((row) => row.status)).toEqual([
      "unknown",
      "unknown",
    ]);
  });
});

describe("subagent api client", () => {
  it("builds URLs and parses responses", async () => {
    const calls: string[] = [];
    const fake = vi.fn(async (input: RequestInfo | URL) => {
      calls.push(String(input));
      return new Response(
        JSON.stringify({ running: 1, limit: 8, agents: [], diagnostics: [] }),
        { status: 200, headers: { "Content-Type": "application/json" } },
      );
    });
    const result = await fetchSubagents("root/s", fake as unknown as typeof fetch);
    expect(calls[0]).toBe("/api/harness/sessions/root%2Fs/subagents");
    expect(result.limit).toBe(8);
  });

  it("posts prompt and interrupt payloads", async () => {
    const captured: Array<{ url: string; init?: RequestInit }> = [];
    const fake = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      captured.push({ url: String(input), init });
      return new Response(JSON.stringify({ messageId: "m1", accepted: true }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    });
    const sent = await sendSubagentMessage(
      "root",
      "researcher",
      "hi",
      "queue",
      fake as unknown as typeof fetch,
    );
    expect(sent.messageId).toBe("m1");
    expect(captured[0].url).toBe(
      "/api/harness/sessions/root/subagents/prompt",
    );
    expect(JSON.parse(String(captured[0].init?.body))).toEqual({
      agent: "researcher",
      message: "hi",
      delivery: "queue",
    });
    await interruptSubagent("root", "researcher", fake as unknown as typeof fetch);
    expect(captured[1].url).toBe(
      "/api/harness/sessions/root/subagents/interrupt",
    );
    expect(JSON.parse(String(captured[1].init?.body))).toEqual({
      agent: "researcher",
    });
  });

  it("surfaces typed error codes", async () => {
    const fake = vi.fn(async () => {
      return new Response(
        JSON.stringify({
          error: { code: "ACTIVATION_CLOSING", message: "closing; retry" },
        }),
        { status: 409, headers: { "Content-Type": "application/json" } },
      );
    });
    await expect(
      sendSubagentMessage(
        "root",
        "researcher",
        "hi",
        "steer",
        fake as unknown as typeof fetch,
      ),
    ).rejects.toMatchObject({
      name: "SubagentApiError",
      code: "ACTIVATION_CLOSING",
      message: "closing; retry",
    } satisfies Partial<SubagentApiError>);
  });
});

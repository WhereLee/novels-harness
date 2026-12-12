import type { TranscriptEntry } from "../../harness/contract";
import type { ProcessStep } from "../../types";

const DETAIL_LIMIT = 24;

function flatten(text: string): string {
  return text.replace(/\s+/g, " ").trim();
}

function truncate(text: string, limit = DETAIL_LIMIT): string {
  const flat = flatten(text);
  return flat.length > limit ? `${flat.slice(0, limit)}…` : flat;
}

function quote(value: unknown): string {
  const text =
    typeof value === "string"
      ? value
      : value === null || value === undefined
        ? ""
        : String(value);
  return text.trim() ? `「${truncate(text)}」` : "";
}

function parseArguments(raw: string): Record<string, unknown> {
  try {
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === "object"
      ? (parsed as Record<string, unknown>)
      : {};
  } catch {
    return {};
  }
}

/** Reader-facing narration for one tool call; no raw reasoning or content. */
export function describeTool(
  name: string,
  rawArguments: string,
): { label: string; detail: string } {
  const args = parseArguments(rawArguments);
  switch (name) {
    case "search_text": {
      const pattern = args.pattern ?? args.query;
      const chapter = Number(args.chapter);
      const detail = [
        quote(pattern),
        Number.isInteger(chapter) && chapter > 0
          ? `第 ${chapter} 章`
          : "",
      ]
        .filter(Boolean)
        .join(" · ");
      return { label: "检索原文", detail };
    }
    case "read_chapter": {
      const chapter = Number(args.chapter);
      const start = Number(args.start);
      const end = Number(args.end);
      const place =
        Number.isInteger(chapter) && chapter > 0
          ? `第 ${chapter} 章`
          : "原文";
      const lines =
        Number.isInteger(start) && start > 0
          ? `${start}–${Number.isInteger(end) && end > 0 ? end : start} 行`
          : "";
      return { label: "读原文", detail: [place, lines].filter(Boolean).join(" · ") };
    }
    case "web_search":
      return { label: "联网检索", detail: quote(args.query) };
    case "ask_user":
      return { label: "向你确认", detail: quote(args.question) };
    case "update_reading_profile":
      return { label: "更新阅读档案", detail: "" };
    default:
      return { label: name || "调用工具", detail: "" };
  }
}

/** Group tool calls by turn; a call is done once its result entry arrived. */
export function stepsByTurn(
  entries: TranscriptEntry[],
): Map<number, ProcessStep[]> {
  const settled = new Set<string>();
  for (const entry of entries) {
    if (entry.type !== "tool/result") continue;
    const id = entry.message?.toolCallId;
    if (typeof id === "string" && id) settled.add(id);
  }
  const byTurn = new Map<number, ProcessStep[]>();
  for (const entry of entries) {
    if (entry.type !== "assistant/message" || typeof entry.turn !== "number") {
      continue;
    }
    for (const block of entry.message?.content ?? []) {
      if (block.type !== "tool-call") continue;
      const { label, detail } = describeTool(block.name, block.arguments);
      const steps = byTurn.get(entry.turn) ?? [];
      steps.push({
        id: block.id,
        kind: block.name,
        label,
        detail,
        status: settled.has(block.id) ? "done" : "running",
      });
      byTurn.set(entry.turn, steps);
    }
  }
  return byTurn;
}

export type LiveProgress = {
  steps: ProcessStep[];
  current: ProcessStep | null;
  writing: boolean;
};

import type {
  JobCatalogEntry,
  JobCatalogView,
  PendingAskView,
  SessionListView,
  SubagentCatalogEntry,
  SubagentCatalogView,
  SubagentRunView,
  TranscriptEntry,
  TranscriptView,
  TurnView,
} from "./contract";
import type { JobList, JobRow } from "./jobsApi";
import type { ProjectionState } from "./store";

export type ConversationMessage = {
  id: string;
  role: string;
  text: string;
  seq?: number;
  entryType?: string;
  clientMessageId?: string;
  pending?: boolean;
  pendingState?: "sending" | "accepted" | "failed";
  callView?: unknown;
  resultView?: unknown;
};

export type RenderWindow = {
  visible: ConversationMessage[];
  hidden: number;
};

export const RENDER_LIMIT = 200;

export function textOfMessage(message: {
  content?: Array<{ type?: string; text?: unknown }>;
}): string {
  if (!Array.isArray(message.content)) return "";
  return message.content
    .filter((block) => block?.type === "text" && typeof block.text === "string")
    .map((block) => block.text as string)
    .join("");
}

export function reasoningOfMessage(message: {
  content?: Array<{ type?: string; text?: unknown }>;
}): string {
  if (!Array.isArray(message.content)) return "";
  return message.content
    .filter(
      (block) => block?.type === "reasoning" && typeof block.text === "string",
    )
    .map((block) => block.text as string)
    .join("");
}

export function transcriptEntries(state: ProjectionState): TranscriptEntry[] {
  const view = state.rows.transcript?.value as TranscriptView | undefined;
  return view && Array.isArray(view.messages) ? view.messages : [];
}

export function activeTurn(state: ProjectionState): TurnView | null {
  const value = state.rows.activeTurn?.value;
  return value && typeof value === "object" ? (value as TurnView) : null;
}

export function sessionSummary(state: ProjectionState): SessionListView | null {
  const value = state.rows.sessionList?.value;
  return value && typeof value === "object" ? (value as SessionListView) : null;
}

export function pendingAsk(state: ProjectionState): PendingAskView | null {
  const value = state.rows.pendingAsk?.value;
  return value && typeof value === "object" ? (value as PendingAskView) : null;
}

export function subagentChildren(state: ProjectionState): SubagentCatalogEntry[] {
  const view = state.rows.subagentCatalog?.value as
    | SubagentCatalogView
    | undefined;
  return view && Array.isArray(view.children) ? view.children : [];
}

export function jobCatalogEntries(state: ProjectionState): JobCatalogEntry[] {
  const view = state.rows.jobCatalog?.value as JobCatalogView | undefined;
  return view && Array.isArray(view.jobs) ? view.jobs : [];
}

export function jobCatalogSignature(entries: JobCatalogEntry[]): string {
  return entries.map((job) => `${job.jobId}:${job.status}`).join(",");
}

export function jobRowObservable(row: JobRow): boolean {
  return (
    row.source === "live" &&
    (row.status === "running" ||
      row.status === "stopping" ||
      (row.output !== undefined && row.output.total > 0))
  );
}

export function jobRowKillable(row: JobRow): boolean {
  return (
    row.source === "live" &&
    (row.status === "running" || row.status === "stopping")
  );
}

export function mergeJobRows(
  durable: JobCatalogEntry[],
  list: JobList | null,
): JobRow[] {
  const live = list?.jobs ?? [];
  const liveIds = new Set(live.map((row) => row.id));
  const durableRows: JobRow[] = durable
    .filter((job) => !liveIds.has(job.jobId))
    .map((job) => ({
      id: job.jobId,
      kind: job.kind,
      label: job.label,
      status: job.status,
      startedAt: job.startedAt,
      source: "durable" as const,
      ...(job.finishedAt != null ? { finishedAt: job.finishedAt } : {}),
      ...(job.cause != null ? { cause: job.cause } : {}),
      ...(job.detail != null ? { detail: job.detail } : {}),
      ...(job.producerReported != null
        ? { producerReported: job.producerReported }
        : {}),
    }));
  return [...live, ...durableRows];
}

export function subagentRunView(state: ProjectionState): SubagentRunView | null {
  const value = state.rows.subagentRun?.value;
  return value && typeof value === "object" ? (value as SubagentRunView) : null;
}

export type SubagentPanelRow = SubagentCatalogEntry & {
  status: string;
  stopReason: string | null;
};

export function mergeSubagentRows(
  children: SubagentCatalogEntry[],
  list: {
    agents: Array<{
      childId: string;
      status: string;
      stopReason: string | null;
    }>;
  } | null,
): SubagentPanelRow[] {
  return children.map((child) => {
    const info = list?.agents.find((agent) => agent.childId === child.childId);
    return {
      ...child,
      status: info?.status ?? "unknown",
      stopReason: info?.stopReason ?? null,
    };
  });
}

export function conversation(state: ProjectionState): ConversationMessage[] {
  const entries = transcriptEntries(state);
  // Pending echoes are retired by client message id only: the server echoes
  // the client id on the durable message, so no text matching is needed.
  const durableIds = new Set<string>();
  for (const entry of entries) {
    const id = entry.message?.id;
    if (typeof id === "string" && id !== "") durableIds.add(id);
  }
  const usedIds = new Set<string>();
  const uniqueId = (base: string): string => {
    let candidate = base;
    let suffix = 1;
    while (usedIds.has(candidate)) {
      suffix += 1;
      candidate = `${base}#${suffix}`;
    }
    usedIds.add(candidate);
    return candidate;
  };
  const messages: ConversationMessage[] = entries.map((entry) => {
    const clientMessageId = entry.message?.id;
    return {
      id: uniqueId(`seq:${entry.seq}`),
      role: entry.message?.role ?? "assistant",
      text: textOfMessage(entry.message ?? {}),
      seq: entry.seq,
      entryType: entry.type,
      clientMessageId,
      callView: entry.callView,
      resultView: entry.resultView,
    };
  });
  for (const item of state.pending) {
    if (durableIds.has(item.clientMessageId)) continue;
    messages.push({
      id: uniqueId(`pending:${item.clientMessageId}`),
      role: "user",
      text: item.text,
      clientMessageId: item.clientMessageId,
      pending: true,
      pendingState: item.state,
    });
  }
  return messages;
}

/**
 * Transient assistant text for the active turn. The same text already present
 * on the last durable assistant entry is suppressed so a committed
 * assistant/message never renders twice.
 */
export function assistantDraft(state: ProjectionState): TurnView | null {
  const turn = activeTurn(state);
  if (turn === null) return null;
  const text = turn.text ?? "";
  if (!text.trim()) return null;
  const entries = transcriptEntries(state);
  const last = entries[entries.length - 1];
  if (
    last !== undefined &&
    last.message?.role === "assistant" &&
    textOfMessage(last.message) === text
  ) {
    return null;
  }
  return turn;
}

export function renderWindow(
  messages: ConversationMessage[],
  limit = RENDER_LIMIT,
): RenderWindow {
  if (messages.length <= limit) {
    return { visible: messages, hidden: 0 };
  }
  return {
    visible: messages.slice(messages.length - limit),
    hidden: messages.length - limit,
  };
}

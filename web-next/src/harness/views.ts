import type {
  PendingAskView,
  SessionListView,
  SubagentCatalogEntry,
  SubagentCatalogView,
  SubagentRunView,
  TranscriptEntry,
  TranscriptView,
  TurnView,
} from "./contract";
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
  const durableIds = new Set<string>();
  const messages: ConversationMessage[] = entries.map((entry) => {
    const clientMessageId = entry.message?.id;
    if (typeof clientMessageId === "string" && clientMessageId) {
      durableIds.add(clientMessageId);
    }
    return {
      id: `seq:${entry.seq}`,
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
      id: `pending:${item.clientMessageId}`,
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

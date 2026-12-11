import type { BookRecord, Citation, SessionSummary } from "../types";

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail: string;
    try {
      const data = (await response.json()) as { detail?: string };
      detail = String(data.detail || "");
    } catch {
      detail = "";
    }
    throw new Error(detail || response.statusText || `请求失败（${response.status}）`);
  }
  return (await response.json()) as T;
}

export type HarnessSessionRow = {
  id: string;
  bookId: string;
  title: string;
  created_at: string;
  updated_at: string;
  status: string;
  message_count: number;
  answered_count: number;
  turn_count?: number;
  active_turn: number;
};

export async function listHarnessSessions(
  bookId: string,
): Promise<HarnessSessionRow[]> {
  return readJson<HarnessSessionRow[]>(
    await fetch(`/api/harness/books/${encodeURIComponent(bookId)}/sessions`),
  );
}

export async function createHarnessSession(
  bookId: string,
  title = "",
): Promise<HarnessSessionRow> {
  return readJson<HarnessSessionRow>(
    await fetch(
      `/api/harness/books/${encodeURIComponent(bookId)}/sessions`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ title }),
      },
    ),
  );
}

export async function deleteHarnessSession(
  sessionId: string,
): Promise<{ deleted: boolean }> {
  return readJson<{ deleted: boolean }>(
    await fetch(
      `/api/harness/sessions/${encodeURIComponent(sessionId)}`,
      { method: "DELETE" },
    ),
  );
}

export function toSessionSummary(
  book: BookRecord,
  row: HarnessSessionRow,
): SessionSummary {
  return {
    id: row.id,
    book_id: book.id,
    title: row.title || "新对话",
    created_at: row.created_at,
    updated_at: row.updated_at,
    pending_ask: null,
    message_count: row.message_count,
    answered_count: row.answered_count,
    turn_count: row.turn_count ?? 0,
    active_turn_id: row.active_turn ? String(row.active_turn) : "",
    active_status: row.status === "running" ? "running" : "",
  };
}

export function citationsOf(message: {
  citations?: Citation[];
}): Citation[] {
  return Array.isArray(message.citations) ? message.citations : [];
}

import type {
  ActiveTurn,
  BookDetail,
  BookRecord,
  CancelledPayload,
  Citation,
  CompactResult,
  ContextInfo,
  DonePayload,
  ErrorPayload,
  HarnessSessionRow,
  Health,
  KnowledgeOverview,
  KnowledgePriorItem,
  KnowledgeProbeItem,
  KnowledgeReports,
  KnowledgeWikiItem,
  ProcessStep,
  SessionMeta,
  SessionProjectionView,
  StatusPayload,
} from "./types";

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const data = await response.json();
      detail = data.detail || detail;
    } catch {
      // keep status text
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export async function getHealth(): Promise<Health> {
  return readJson<Health>(await fetch("/api/health"));
}

export async function listBooks(): Promise<BookRecord[]> {
  return readJson<BookRecord[]>(await fetch("/api/books"));
}

export async function getBook(bookId: string): Promise<BookDetail> {
  return readJson<BookDetail>(await fetch(`/api/books/${bookId}`));
}

export async function uploadBook(
  file: File,
  title: string,
  author: string,
): Promise<BookRecord> {
  const form = new FormData();
  form.append("file", file);
  form.append("title", title);
  form.append("author", author);
  return readJson<BookRecord>(
    await fetch("/api/books", { method: "POST", body: form }),
  );
}

export async function listSessions(bookId: string): Promise<SessionMeta[]> {
  return readJson<SessionMeta[]>(await fetch(`/api/books/${bookId}/sessions`));
}

export async function createSession(bookId: string): Promise<SessionMeta> {
  return readJson<SessionMeta>(
    await fetch(`/api/books/${bookId}/sessions`, { method: "POST" }),
  );
}

export async function listHarnessSessions(
  bookId: string,
): Promise<HarnessSessionRow[]> {
  return readJson<HarnessSessionRow[]>(
    await fetch(`/api/books/${bookId}/harness/sessions`),
  );
}

export async function getSessionProjections(
  sessionId: string,
): Promise<SessionProjectionView> {
  return readJson<SessionProjectionView>(
    await fetch(`/api/sessions/${sessionId}/projections`),
  );
}

export async function deleteSession(
  sessionId: string,
): Promise<{ deleted: boolean }> {
  return readJson<{ deleted: boolean }>(
    await fetch(`/api/sessions/${sessionId}`, { method: "DELETE" }),
  );
}

export type SessionDetail = {
  session: SessionMeta;
  book: BookRecord;
  messages: Array<{ role: "user" | "assistant"; content: string }>;
  turns: Array<{
    question: string;
    answer: string;
    turn_id?: string;
    status?: string;
    error?: string;
    elapsed_ms?: number;
    ask: SessionMeta["pending_ask"];
    citations: Citation[];
    observed_spans?: number | null;
    stale_corpus?: boolean;
    reasoning?: string;
    process?: ProcessStep[];
    timings?: Record<string, number>;
    protocol?: string;
    usage?: Record<string, number>;
  }>;
  active_turn: ActiveTurn | null;
  pending_ask: SessionMeta["pending_ask"];
};

export async function getSession(sessionId: string): Promise<SessionDetail> {
  return readJson<SessionDetail>(await fetch(`/api/sessions/${sessionId}`));
}

export type CancelResult = {
  cancelled: boolean;
  settled: boolean;
};

export async function cancelSession(sessionId: string): Promise<CancelResult> {
  const response = await fetch(`/api/sessions/${sessionId}/cancel`, {
    method: "POST",
  });
  if (!response.ok) {
    throw new Error("停止请求失败了。");
  }
  const data = (await response.json()) as {
    cancelled?: boolean;
    settled?: boolean;
  };
  return {
    cancelled: Boolean(data.cancelled),
    settled: Boolean(data.settled),
  };
}

export async function getSessionContext(
  sessionId: string,
): Promise<ContextInfo> {
  return readJson<ContextInfo>(
    await fetch(`/api/sessions/${sessionId}/context`),
  );
}

export async function compactSession(
  sessionId: string,
): Promise<CompactResult> {
  return readJson<CompactResult>(
    await fetch(`/api/sessions/${sessionId}/compact`, { method: "POST" }),
  );
}

export async function getKnowledgeOverview(
  bookId: string,
): Promise<KnowledgeOverview> {
  return readJson<KnowledgeOverview>(
    await fetch(`/api/books/${bookId}/knowledge/overview`),
  );
}

export async function getKnowledgeWiki(
  bookId: string,
  query = "",
  status?: string,
): Promise<KnowledgeWikiItem[]> {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (status) params.set("status", status);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return readJson<KnowledgeWikiItem[]>(
    await fetch(`/api/books/${bookId}/knowledge/wiki${suffix}`),
  );
}

export async function getKnowledgePriors(
  bookId: string,
  status?: string,
): Promise<KnowledgePriorItem[]> {
  const suffix = status ? `?status=${encodeURIComponent(status)}` : "";
  return readJson<KnowledgePriorItem[]>(
    await fetch(`/api/books/${bookId}/knowledge/priors${suffix}`),
  );
}

export async function getKnowledgeProbes(
  bookId: string,
): Promise<KnowledgeProbeItem[]> {
  return readJson<KnowledgeProbeItem[]>(
    await fetch(`/api/books/${bookId}/knowledge/probes`),
  );
}

export async function getKnowledgeReports(
  bookId: string,
): Promise<KnowledgeReports> {
  return readJson<KnowledgeReports>(
    await fetch(`/api/books/${bookId}/knowledge/reports`),
  );
}

export async function promoteWiki(
  bookId: string,
  entryId: string,
): Promise<KnowledgeWikiItem> {
  return readJson<KnowledgeWikiItem>(
    await fetch(
      `/api/books/${bookId}/knowledge/wiki/${encodeURIComponent(entryId)}/promote`,
      { method: "POST" },
    ),
  );
}

export async function archiveWiki(
  bookId: string,
  entryId: string,
): Promise<KnowledgeWikiItem> {
  return readJson<KnowledgeWikiItem>(
    await fetch(
      `/api/books/${bookId}/knowledge/wiki/${encodeURIComponent(entryId)}/archive`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: "手动归档" }),
      },
    ),
  );
}

export interface KnowledgeJob {
  job_id: string;
  book_id?: string;
  kind: string;
  status: "running" | "succeeded" | "failed";
  result: Record<string, unknown> | null;
  error: string;
  created_at: string;
  finished_at: string;
}

async function postKnowledgeJob(
  path: string,
  body: unknown,
): Promise<KnowledgeJob> {
  return readJson<KnowledgeJob>(
    await fetch(`${path}?async=1`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
}

export async function consolidateKnowledgeAsync(
  bookId: string,
  maxEntries = 12,
): Promise<KnowledgeJob> {
  return postKnowledgeJob(`/api/books/${bookId}/knowledge/consolidate`, {
    max_entries: maxEntries,
  });
}

export async function buildBookMapAsync(
  bookId: string,
  maxChapters = 24,
): Promise<KnowledgeJob> {
  return postKnowledgeJob(`/api/books/${bookId}/book-map/build`, {
    max_chapters: maxChapters,
  });
}

export async function selectPriorAsync(
  bookId: string,
  maxCandidates = 3,
): Promise<KnowledgeJob> {
  return postKnowledgeJob(`/api/books/${bookId}/knowledge/select-prior`, {
    max_candidates: maxCandidates,
  });
}

export async function runKnowledgeEvalAsync(
  bookId: string,
  minPassRate = 0.8,
): Promise<KnowledgeJob> {
  return postKnowledgeJob(`/api/books/${bookId}/knowledge/eval`, {
    min_pass_rate: minPassRate,
  });
}

export async function getKnowledgeJob(
  bookId: string,
  jobId: string,
): Promise<KnowledgeJob> {
  return readJson<KnowledgeJob>(
    await fetch(
      `/api/books/${bookId}/knowledge/jobs/${encodeURIComponent(jobId)}`,
    ),
  );
}

export async function readChapter(
  bookId: string,
  seq: number,
  line: number,
  lineEnd?: number,
  context = 3,
): Promise<{ text: string; title: string }> {
  const start = Math.max(1, line - context);
  const end = Math.max(line + context, (lineEnd ?? line) + context);
  return readJson<{ text: string; title: string }>(
    await fetch(
      `/api/books/${bookId}/chapters/${seq}?start=${start}&end=${end}`,
    ),
  );
}

export type StreamEvent = { id?: number } & (
  | { kind: "status"; data: StatusPayload }
  | { kind: "delta"; data: { text: string } }
  | { kind: "delta_reset"; data: Record<string, never> }
  | { kind: "reasoning"; data: { text: string } }
  | { kind: "process"; data: { step: ProcessStep } }
  | { kind: "heartbeat"; data: { elapsed_ms: number } }
  | { kind: "done"; data: DonePayload }
  | { kind: "cancelled"; data: CancelledPayload }
  | { kind: "error"; data: ErrorPayload }
);

export type SseResult = {
  lastEventId: number;
  terminal: boolean;
};

async function parseError(response: Response): Promise<Error> {
  let detail = response.statusText;
  try {
    const data = await response.json();
    detail = data.detail || detail;
  } catch {
    // keep status text
  }
  return new Error(detail);
}

async function readEventStream(
  response: Response,
  onEvent: (event: StreamEvent) => void,
): Promise<SseResult> {
  if (!response.body) throw new Error("浏览器不支持流式响应");
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let terminal = false;
  let lastEventId = 0;
  const emit = (event: StreamEvent) => {
    if (event.id && event.id > lastEventId) lastEventId = event.id;
    if (
      event.kind === "done" ||
      event.kind === "cancelled" ||
      event.kind === "error"
    ) {
      terminal = true;
    }
    onEvent(event);
  };

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary >= 0) {
      const block = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      const event = parseBlock(block);
      if (event) emit(event);
      boundary = buffer.indexOf("\n\n");
    }
  }
  if (buffer.trim()) {
    const event = parseBlock(buffer);
    if (event) emit(event);
  }
  return { lastEventId, terminal };
}

export async function streamMessage(
  sessionId: string,
  text: string,
  turnId: string,
  lastEventId: number,
  signal: AbortSignal,
  onEvent: (event: StreamEvent) => void,
): Promise<SseResult> {
  const headers: Record<string, string> = {
    "Content-Type": "application/json",
  };
  if (lastEventId > 0) headers["Last-Event-ID"] = String(lastEventId);
  const response = await fetch(`/api/sessions/${sessionId}/messages`, {
    method: "POST",
    headers,
    body: JSON.stringify({
      text,
      turn_id: turnId,
    }),
    signal,
  });
  if (!response.ok) throw await parseError(response);
  return readEventStream(response, onEvent);
}

export async function resumeTurnStream(
  sessionId: string,
  turnId: string,
  lastEventId: number,
  signal: AbortSignal,
  onEvent: (event: StreamEvent) => void,
): Promise<SseResult> {
  const headers: Record<string, string> = {};
  if (lastEventId > 0) headers["Last-Event-ID"] = String(lastEventId);
  const response = await fetch(
    `/api/sessions/${sessionId}/turns/${turnId}/stream`,
    { headers, signal },
  );
  if (response.status === 404) throw new Error("TURN_NOT_FOUND");
  if (!response.ok) throw await parseError(response);
  return readEventStream(response, onEvent);
}

function parseBlock(block: string): StreamEvent | null {
  const lines = block.split("\n");
  let event = "";
  let id: number | undefined;
  const dataLines: string[] = [];
  for (const line of lines) {
    if (line.startsWith("event:")) event = line.slice(6).trim();
    if (line.startsWith("id:")) {
      const parsed = Number(line.slice(3).trim());
      if (Number.isFinite(parsed)) id = parsed;
    }
    if (line.startsWith("data:")) dataLines.push(line.slice(5).trim());
  }
  if (!event || dataLines.length === 0) return null;
  try {
    const data = JSON.parse(dataLines.join("\n"));
    if (event === "status") return { id, kind: "status", data };
    if (event === "delta") return { id, kind: "delta", data };
    if (event === "delta_reset") return { id, kind: "delta_reset", data };
    if (event === "reasoning") return { id, kind: "reasoning", data };
    if (event === "process") return { id, kind: "process", data };
    if (event === "heartbeat") return { id, kind: "heartbeat", data };
    if (event === "done") return { id, kind: "done", data };
    if (event === "cancelled") return { id, kind: "cancelled", data };
    if (event === "error") return { id, kind: "error", data };
  } catch {
    return null;
  }
  return null;
}

export function citationKey(citation: Citation): string {
  return `${citation.chapter}:${citation.line}:${citation.text.slice(0, 24)}`;
}

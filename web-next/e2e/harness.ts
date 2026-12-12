import { expect, type APIRequestContext, type Page } from "@playwright/test";

export type Book = { id: string; title: string };
export type HarnessSession = {
  id: string;
  title?: string;
  answered_count?: number;
  message_count?: number;
  turn_count?: number;
};
export type Picked = { book: Book; session: HarnessSession; url: string };

export async function listBooks(request: APIRequestContext): Promise<Book[]> {
  const response = await request.get("/api/books");
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as Book[];
}

export async function listSessions(
  request: APIRequestContext,
  bookId: string,
): Promise<HarnessSession[]> {
  const response = await request.get(
    `/api/harness/books/${encodeURIComponent(bookId)}/sessions`,
  );
  if (!response.ok()) return [];
  return (await response.json()) as HarnessSession[];
}

export async function pickSession(
  request: APIRequestContext,
  options: { requireAnswered?: boolean } = {},
): Promise<Picked> {
  const books = await listBooks(request);
  expect(books.length, "E2E 需要本地书库：至少一本书").toBeGreaterThan(0);
  for (const book of books) {
    const sessions = await listSessions(request, book.id);
    const session =
      (options.requireAnswered === false
        ? sessions[0]
        : sessions.find((item) => (item.answered_count ?? 0) > 0)) ??
      sessions[0];
    if (session) {
      return {
        book,
        session,
        url: `/books/${book.id}/sessions/${session.id}`,
      };
    }
  }
  throw new Error("E2E 需要预置会话：这本书还没有会话");
}

type JournalEntry = {
  turn?: number;
  answer_chars?: number;
  citations?: unknown[];
};

async function journal(
  request: APIRequestContext,
  sessionId: string,
): Promise<JournalEntry[]> {
  const response = await request.get(`/api/sessions/${sessionId}/journal`);
  if (!response.ok()) return [];
  const payload = (await response.json()) as { entries?: JournalEntry[] };
  return payload.entries ?? [];
}

export async function pickSessionWithCitations(
  request: APIRequestContext,
): Promise<Picked> {
  const books = await listBooks(request);
  expect(books.length, "E2E 需要本地书库：至少一本书").toBeGreaterThan(0);
  for (const book of books) {
    for (const session of (await listSessions(request, book.id)).slice(0, 25)) {
      const entries = await journal(request, session.id);
      if (
        entries.some((entry) =>
          (entry.citations ?? []).some(
            (citation) =>
              (citation as { kind?: string }).kind === "quoted",
          ),
        )
      ) {
        return {
          book,
          session,
          url: `/books/${book.id}/sessions/${session.id}`,
        };
      }
    }
  }
  throw new Error("E2E 需要引用会话：先问一个引用问题再跑");
}

export async function pickLongSession(
  request: APIRequestContext,
): Promise<Picked> {
  const books = await listBooks(request);
  expect(books.length, "E2E 需要本地书库：至少一本书").toBeGreaterThan(0);
  for (const book of books) {
    for (const session of (await listSessions(request, book.id)).slice(0, 30)) {
      const entries = await journal(request, session.id);
      if (entries.some((entry) => (entry.answer_chars ?? 0) >= 600)) {
        return {
          book,
          session,
          url: `/books/${book.id}/sessions/${session.id}`,
        };
      }
    }
  }
  throw new Error("E2E 需要长回答会话：先问一个长问题再跑");
}

export async function createSession(
  request: APIRequestContext,
  bookId: string,
): Promise<HarnessSession> {
  const response = await request.post(
    `/api/harness/books/${encodeURIComponent(bookId)}/sessions`,
    { data: {} },
  );
  expect(response.ok()).toBeTruthy();
  return (await response.json()) as HarnessSession;
}

export async function deleteSession(
  request: APIRequestContext,
  sessionId: string,
): Promise<void> {
  const response = await request.delete(
    `/api/harness/sessions/${encodeURIComponent(sessionId)}`,
  );
  expect(response.ok()).toBeTruthy();
}

export function trackErrors(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (error) => errors.push(`pageerror: ${error.message}`));
  page.on("console", (message) => {
    if (message.type() === "error") {
      errors.push(`console: ${message.text()}`);
    }
  });
  return errors;
}

export type TranscriptEntry = {
  seq: number;
  type: string;
  message: {
    id?: string;
    role: string;
    content: Array<{ type: string; text: string }>;
    citations?: unknown[];
    observedSpans?: number;
  };
  turnStatus?: string;
};

export type TurnView = {
  turn: number;
  turn_id: string;
  status: string;
  started_at: number;
  last_event_seq: number;
  step: number;
  text: string;
  reasoning: string;
};

export type SessionListView = {
  id: string;
  title: string;
  user_message_count: number;
  assistant_message_count: number;
  tool_result_count: number;
  message_count: number;
  active_turn: number;
  status: string;
  updated_at: number;
};

export type ProjectionPatch = {
  key: string;
  stateVersion: number;
  viewSchema: string;
  value: unknown;
};

export type MuxState = {
  sessionId: string;
  transcript: TranscriptEntry[];
  active: TurnView | null;
  latest: TurnView | null;
  ask: { question: string; options: string[] } | null;
  list: Partial<SessionListView>;
};

function transcriptPatch(entries: TranscriptEntry[], version: number): ProjectionPatch {
  return {
    key: "transcript",
    stateVersion: version,
    viewSchema: "transcript.v2",
    value: { messages: entries },
  };
}

function activePatch(turn: TurnView | null, version: number): ProjectionPatch {
  return {
    key: "activeTurn",
    stateVersion: version,
    viewSchema: "activeTurn.v1",
    value: turn,
  };
}

function latestPatch(turn: TurnView | null, version: number): ProjectionPatch {
  return {
    key: "latestTurn",
    stateVersion: version,
    viewSchema: "latestTurn.v1",
    value: turn,
  };
}

function askPatch(
  ask: { question: string; options: string[] } | null,
  version: number,
): ProjectionPatch {
  return {
    key: "pendingAsk",
    stateVersion: version,
    viewSchema: "pendingAsk.v1",
    value: ask,
  };
}

function listPatch(
  base: Partial<SessionListView>,
  version: number,
): ProjectionPatch {
  return {
    key: "sessionList",
    stateVersion: version,
    viewSchema: "sessionList.v1",
    value: {
      id: base.id ?? "",
      title: base.title ?? "",
      user_message_count: base.user_message_count ?? 0,
      assistant_message_count: base.assistant_message_count ?? 0,
      tool_result_count: 0,
      message_count: base.message_count ?? 0,
      active_turn: base.active_turn ?? 0,
      status: base.status ?? "idle",
      updated_at: base.updated_at ?? Date.now(),
    },
  };
}

export function userEntry(
  clientMessageId: string,
  text: string,
  seq: number,
  turn?: number,
): TranscriptEntry {
  return {
    seq,
    ...(turn ? { turn } : {}),
    type: "user/message",
    message: {
      id: clientMessageId,
      role: "user",
      content: [{ type: "text", text }],
    },
  };
}

export function assistantEntry(
  text: string,
  seq: number,
  turnStatus?: string,
  turn?: number,
): TranscriptEntry {
  return {
    seq,
    ...(turn ? { turn } : {}),
    type: "assistant/message",
    message: {
      role: "assistant",
      content: [{ type: "text", text }],
    },
    ...(turnStatus ? { turnStatus } : {}),
  };
}

/**
 * Mock the WebSocket mux for deterministic UI states. Each new connection
 * gets a fresh generation so the client resets its store and applies the
 * current snapshot (this is also what a server restart produces).
 */
export class MuxMock {
  readonly state: MuxState;
  private readonly sockets: unknown[] = [];
  private readonly streams = new Map<
    unknown,
    { generation: number; seq: number; accepted: boolean }
  >();
  private generation = 0;
  private seq = 0;

  constructor(state: MuxState) {
    this.state = state;
  }

  async install(page: Page): Promise<void> {
    await page.routeWebSocket("**/api/remote.mux", (ws) => {
      this.sockets.push(ws);
      ws.onMessage((message) => {
        const data = JSON.parse(String(message)) as {
          type?: string;
          streamId?: string;
          generation?: number;
          seq?: number;
        };
        if (data.type === "open") this.open(ws, String(data.streamId ?? "st1"));
        if (data.type === "accept") {
          const stream = this.streams.get(ws);
          if (!stream || stream.accepted) return;
          if (
            data.generation === stream.generation &&
            data.seq === stream.seq
          ) {
            stream.accepted = true;
          }
        }
      });
    });
  }

  private open(
    ws: { send(data: string): void },
    streamId: string,
  ): void {
    this.generation += 1;
    const view = this.state;
    // The baseline must cover every entry already in the snapshot, like the
    // real server (snapshot.seq == last durable seq).
    this.seq = Math.max(
      this.seq,
      ...view.transcript.map((entry) => entry.seq),
      0,
    );
    this.streams.set(ws, {
      generation: this.generation,
      seq: this.seq,
      accepted: false,
    });
    const snapshot = {
      contractVersion: 1,
      sessionId: view.sessionId,
      seq: this.seq,
      header: {
        version: 1,
        id: view.sessionId,
        createdAt: Date.now(),
        isSeeded: false,
        delegationDepth: 0,
        agentPreset: "",
        metadata: { bookId: "", title: "", corpusFingerprint: "" },
        cwd: "",
      },
      projections: {
        transcript: transcriptPatch(view.transcript, 1),
        sessionList: listPatch(
          { id: view.sessionId, ...view.list },
          1,
        ),
        activeTurn: activePatch(view.active, 1),
        latestTurn: latestPatch(view.latest, 1),
        pendingAsk: askPatch(view.ask, 1),
      },
    };
    ws.send(
      JSON.stringify({
        type: "open",
        streamId,
        generation: this.generation,
        seq: this.seq,
        snapshot,
      }),
    );
  }

  emit(patches: ProjectionPatch[]): void {
    this.seq += 1;
    const frame = JSON.stringify({
      type: "item",
      streamId: "st1",
      generation: this.generation,
      seq: this.seq,
      patches,
    });
    for (const socket of this.sockets) {
      if (!this.streams.get(socket)?.accepted) continue;
      try {
        (socket as { send(data: string): void }).send(frame);
      } catch {
        // closed socket: ignore
      }
    }
  }

  emitTranscript(
    entries: TranscriptEntry[],
    extra: {
      active?: TurnView | null;
      latest?: TurnView | null;
      ask?: { question: string; options: string[] } | null;
      list?: Partial<SessionListView>;
    } = {},
  ): void {
    this.state.transcript = entries;
    if ("active" in extra) this.state.active = extra.active ?? null;
    if ("latest" in extra) this.state.latest = extra.latest ?? null;
    if ("ask" in extra) this.state.ask = extra.ask ?? null;
    if (extra.list) this.state.list = { ...this.state.list, ...extra.list };
    const patches: ProjectionPatch[] = [transcriptPatch(entries, 2)];
    if ("active" in extra) patches.push(activePatch(extra.active ?? null, 2));
    if ("latest" in extra) patches.push(latestPatch(extra.latest ?? null, 2));
    if ("ask" in extra) patches.push(askPatch(extra.ask ?? null, 2));
    if (extra.list)
      patches.push(listPatch({ id: this.state.sessionId, ...this.state.list }, 2));
    this.emit(patches);
  }

  closeAll(): void {
    for (const socket of this.sockets) {
      try {
        (socket as { close(): void }).close();
      } catch {
        // already closed
      }
    }
  }

  turn(status: string, text = "", turn = 1): TurnView {
    return {
      turn,
      turn_id: "",
      status,
      started_at: Date.now(),
      last_event_seq: this.seq + 1,
      step: 1,
      text,
      reasoning: "",
    };
  }
}

export function mockSubmit(
  page: Page,
  handler: (
    body: { text?: string; clientMessageId?: string },
    call: number,
  ) => Promise<void> | void,
): void {
  let call = 0;
  void page.route("**/api/harness/sessions/*/messages", async (route) => {
    const body = (route.request().postDataJSON() ?? {}) as {
      text?: string;
      clientMessageId?: string;
    };
    call += 1;
    await handler(body, call);
    await route.fulfill({
      status: 202,
      contentType: "application/json",
      body: JSON.stringify({ accepted: true }),
    });
  });
}

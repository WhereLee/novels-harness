import type { ItemFrame, OpenFrame, TranscriptEntry } from "./contract";
import { decodeServerFrame } from "./contract";
import type { SocketLike } from "./transport";

export function userEntry(seq: number, text: string, id?: string): TranscriptEntry {
  return {
    seq,
    type: "user/message",
    message: {
      role: "user",
      content: [{ type: "text", text }],
      ...(id ? { id } : {}),
    },
  };
}

export function assistantEntry(seq: number, text: string): TranscriptEntry {
  return {
    seq,
    type: "assistant/message",
    message: {
      role: "assistant",
      content: [{ type: "text", text }],
      source: { kind: "model", provider: "p", model: "m" },
    },
  };
}

export function makeSnapshot(options: {
  seq: number;
  generation?: number;
  sessionId?: string;
  messages?: TranscriptEntry[];
  activeText?: string | null;
  activeSeq?: number;
  ask?: { question: string; options?: string[] } | null;
}): OpenFrame {
  const sessionId = options.sessionId ?? "s1";
  const messages = options.messages ?? [];
  const activeText = options.activeText ?? null;
  const generation = options.generation ?? 1;
  const activeTurn =
    activeText === null
      ? null
      : {
          turn: 1,
          turn_id: "t1",
          status: "running",
          started_at: 0,
          last_event_seq: options.activeSeq ?? options.seq,
          step: 1,
          text: activeText,
          reasoning: "",
        };
  return decodeServerFrame({
    type: "open",
    streamId: "st1",
    generation,
    seq: options.seq,
    snapshot: {
      contractVersion: 1,
      sessionId,
      seq: options.seq,
      header: { id: sessionId },
      projections: {
        transcript: {
          key: "transcript",
          stateVersion: 2,
          viewSchema: "transcript.v2",
          value: { messages },
        },
        sessionList: {
          key: "sessionList",
          stateVersion: 1,
          viewSchema: "sessionList.v1",
          value: {
            id: sessionId,
            title: "T",
            user_message_count: messages.filter((m) => m.message.role === "user").length,
            assistant_message_count: messages.filter((m) => m.message.role === "assistant").length,
            tool_result_count: 0,
            message_count: messages.length,
            active_turn: activeText === null ? 0 : 1,
            status: activeText === null ? "idle" : "running",
            updated_at: 0,
          },
        },
        activeTurn: {
          key: "activeTurn",
          stateVersion: 1,
          viewSchema: "activeTurn.v1",
          value: activeTurn,
        },
        latestTurn: {
          key: "latestTurn",
          stateVersion: 1,
          viewSchema: "latestTurn.v1",
          value: activeTurn,
        },
        pendingAsk: {
          key: "pendingAsk",
          stateVersion: 1,
          viewSchema: "pendingAsk.v1",
          value: options.ask ?? null,
        },
      },
    },
  }) as OpenFrame;
}

export function makeItem(
  seq: number,
  patches: Array<{ key: string; value: unknown; stateVersion?: number; viewSchema?: string }>,
  options: { generation?: number; repair?: boolean } = {},
): ItemFrame {
  return {
    type: "item",
    streamId: "st1",
    generation: options.generation ?? 1,
    seq,
    patches: patches.map((patch) => ({
      key: patch.key as ItemFrame["patches"][number]["key"],
      stateVersion: patch.stateVersion ?? 1,
      viewSchema: patch.viewSchema ?? `${patch.key}.v1`,
      value: patch.value,
    })),
    ...(options.repair ? { repair: true } : {}),
  };
}

export class FakeSocket implements SocketLike {
  static instances: FakeSocket[] = [];
  sent: string[] = [];
  closed = false;
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: unknown }) => void) | null = null;
  onclose: (() => void) | null = null;
  onerror: (() => void) | null = null;

  constructor(readonly url: string) {
    FakeSocket.instances.push(this);
  }

  static reset(): void {
    FakeSocket.instances = [];
  }

  send(data: string): void {
    this.sent.push(data);
  }

  close(): void {
    this.closed = true;
  }

  open(): void {
    this.onopen?.();
  }

  receive(frame: unknown): void {
    this.onmessage?.({ data: JSON.stringify(frame) });
  }

  serverClose(): void {
    this.onclose?.();
  }

  sentFrames(): Array<Record<string, unknown>> {
    return this.sent.map((item) => JSON.parse(item) as Record<string, unknown>);
  }
}

export class FakeScheduler {
  private timers = new Map<number, { run: () => void; ms: number }>();
  private nextId = 1;

  setTimer = (run: () => void, ms: number): number => {
    const id = this.nextId++;
    this.timers.set(id, { run, ms });
    return id;
  };

  clearTimer = (id: number): void => {
    this.timers.delete(id);
  };

  get pending(): number {
    return this.timers.size;
  }

  nextDelay(): number | null {
    for (const timer of this.timers.values()) return timer.ms;
    return null;
  }

  runNext(): boolean {
    const entry = this.timers.entries().next();
    if (entry.done) return false;
    this.timers.delete(entry.value[0]);
    entry.value[1].run();
    return true;
  }
}

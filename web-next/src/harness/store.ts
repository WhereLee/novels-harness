import {
  PROJECTION_KEYS,
  ProtocolViolation,
  type ItemFrame,
  type OpenFrame,
  type Patch,
  type ProjectionKey,
  type TranscriptView,
} from "./contract";
import { retirePendingEchoes } from "./views";

export type ConnectionStatus =
  | "connecting"
  | "awaiting_accept"
  | "live"
  | "repairing"
  | "reconnecting"
  | "ended"
  | "error";

export type PendingSubmission = {
  clientMessageId: string;
  text: string;
  state: "sending" | "accepted" | "failed";
  /** Cursor when the echo was created; durable entries at or before it predate the echo. */
  afterSeq?: number;
  error?: string;
};

export type ProjectionRow = { value: unknown; seq: number };

export type ProjectionState = {
  sessionId: string;
  status: ConnectionStatus;
  generation: number;
  cursor: number;
  rows: Readonly<Partial<Record<ProjectionKey, ProjectionRow>>>;
  pending: readonly PendingSubmission[];
  repairs: number;
  lastError: string | null;
  endReason: string | null;
};

type Listener = () => void;

type ItemResult = "applied" | "ignored" | "gap";

export class ProjectionStore {
  private state: ProjectionState;
  private pendingBaseline: OpenFrame | null = null;
  private allowRewind = false;
  /**
   * Highest numeric seq of an id-less transcript entry already claimed by
   * text-fallback retirement. Later frames skip id-less entries at or below it
   * so one echo never consumes its same-text siblings. It lives for the whole
   * ProjectionStore lifetime and is never reset on baseline/repair: each store
   * is bound to one session (runtime.ts creates one per SessionRuntime, which
   * useSessionRuntime memoizes per sessionId), and transcript entry seqs are
   * session-wide event seqs that keep their values and grow across resync and
   * repair pages instead of being renumbered.
   */
  private textFallbackWatermark: number | null = null;
  private readonly listeners = new Set<Listener>();

  constructor(sessionId: string) {
    this.state = {
      sessionId,
      status: "connecting",
      generation: 0,
      cursor: 0,
      rows: {},
      pending: [],
      repairs: 0,
      lastError: null,
      endReason: null,
    };
  }

  getState(): ProjectionState {
    return this.state;
  }

  subscribe(listener: Listener): () => void {
    this.listeners.add(listener);
    return () => {
      this.listeners.delete(listener);
    };
  }

  private update(patch: Partial<ProjectionState>): void {
    this.state = { ...this.state, ...patch };
    for (const listener of [...this.listeners]) listener();
  }

  markConnecting(): void {
    if (this.state.status === "ended" || this.state.status === "error") return;
    this.update({ status: "connecting", lastError: null });
  }

  markReconnecting(): void {
    if (this.state.status === "ended" || this.state.status === "error") return;
    this.pendingBaseline = null;
    this.update({ status: "reconnecting" });
  }

  /** The server asked the stream to resync: the next baseline may rewind. */
  markResync(): void {
    if (this.state.status === "ended" || this.state.status === "error") return;
    this.pendingBaseline = null;
    this.allowRewind = true;
    this.update({ status: "reconnecting", endReason: null });
  }

  markRepairing(): void {
    this.update({ status: "repairing" });
  }

  fail(message: string): void {
    this.pendingBaseline = null;
    this.update({ status: "error", lastError: message });
  }

  end(reason: string): void {
    this.pendingBaseline = null;
    this.update({ status: "ended", endReason: reason });
  }

  get pendingBaselineFrame(): OpenFrame | null {
    return this.pendingBaseline;
  }

  /** Stage a new Host baseline without touching visible rows. */
  proposeBaseline(frame: OpenFrame): void {
    if (this.state.status === "ended" || this.state.status === "error") {
      throw new ProtocolViolation("baseline is not accepted in a terminal state");
    }
    const snapshot = frame.snapshot;
    for (const key of Object.keys(snapshot.projections)) {
      if (!(PROJECTION_KEYS as readonly string[]).includes(key)) {
        throw new ProtocolViolation(`snapshot projection key ${key} is outside the contract`);
      }
    }
    if (frame.generation < this.state.generation) {
      throw new ProtocolViolation("baseline generation is stale");
    }
    this.pendingBaseline = frame;
    this.update({ status: "awaiting_accept", lastError: null });
  }

  /** Promote the staged baseline. Rows are replaced in one synchronous step. */
  acceptBaseline(generation?: number, seq?: number, options: { rewind?: boolean } = {}): void {
    const frame = this.pendingBaseline;
    if (frame === null) {
      throw new ProtocolViolation("no baseline to accept");
    }
    if (generation !== undefined && generation !== frame.generation) {
      throw new ProtocolViolation("accept generation does not match the baseline");
    }
    if (seq !== undefined && seq !== frame.seq) {
      throw new ProtocolViolation("accept seq does not match the baseline");
    }
    const baselineSeq = frame.seq;
    const rewind = options.rewind === true || this.allowRewind;
    this.allowRewind = false;
    if (!rewind && baselineSeq < this.state.cursor) {
      throw new ProtocolViolation("baseline seq is behind the cursor");
    }
    let rows: Partial<Record<ProjectionKey, ProjectionRow>>;
    if (rewind) {
      // A resync baseline is authoritative: drop rows from the old history
      // instead of merging, because the server's read model shrank.
      rows = {};
      for (const key of PROJECTION_KEYS) {
        const entry = frame.snapshot.projections[key];
        if (entry !== undefined) {
          rows[key] = { value: entry.value, seq: baselineSeq };
        }
      }
    } else {
      rows = { ...this.state.rows };
      for (const key of PROJECTION_KEYS) {
        const entry = frame.snapshot.projections[key];
        if (entry === undefined) {
          const row = rows[key];
          if (row !== undefined && row.seq <= baselineSeq) delete rows[key];
          continue;
        }
        const existing = rows[key];
        if (existing !== undefined && existing.seq > baselineSeq) continue;
        rows[key] = { value: entry.value, seq: baselineSeq };
      }
    }
    this.pendingBaseline = null;
    // The text-fallback watermark survives baseline replacement: a resynced
    // page replays the same session event seqs, so an id-less entry already
    // consumed by one echo must not retire its same-text siblings again.
    this.update({
      status: "live",
      generation: frame.generation,
      cursor: baselineSeq,
      rows,
      lastError: null,
      endReason: null,
    });
    this.reconcilePending();
  }

  applyItem(frame: ItemFrame): ItemResult {
    const state = this.state;
    if (frame.generation !== state.generation) {
      if (frame.generation < state.generation) return "ignored";
      throw new ProtocolViolation("item generation is ahead of the connection");
    }
    if (state.status === "awaiting_accept") {
      throw new ProtocolViolation("item arrived before accept");
    }
    if (state.status !== "live") return "ignored";
    if (frame.seq <= state.cursor) return "ignored";
    if (frame.seq > state.cursor + 1) return "gap";
    const rows = this.rowsWithPatches(frame.patches, frame.seq);
    this.update({ rows, cursor: frame.seq });
    this.reconcilePending();
    return "applied";
  }

  applyRepair(frame: ItemFrame): void {
    const state = this.state;
    if (state.status !== "repairing") {
      throw new ProtocolViolation("repair is not expected in this state");
    }
    if (frame.generation !== state.generation) {
      throw new ProtocolViolation("repair generation is not current");
    }
    if (!frame.repair) {
      throw new ProtocolViolation("repair frame is missing its flag");
    }
    if (frame.seq < state.cursor) {
      throw new ProtocolViolation("repair page is behind the cursor");
    }
    const covered = new Set(frame.patches.map((patch) => patch.key));
    const missing = Object.keys(state.rows).filter((key) => !covered.has(key as ProjectionKey));
    if (missing.length > 0) {
      throw new ProtocolViolation(
        `repair page does not cover applied projections: ${missing.sort().join(", ")}`,
      );
    }
    const rows = this.rowsWithPatches(frame.patches, frame.seq);
    // A repair page replaces the transcript projection wholesale with the same
    // session event seqs, so the text-fallback watermark must persist: replaying
    // an already-claimed id-less entry must not retire another same-text echo.
    this.update({ cursor: frame.seq, status: "live", repairs: state.repairs + 1, rows });
    this.reconcilePending();
  }

  private rowsWithPatches(
    patches: Patch[],
    seq: number,
  ): Partial<Record<ProjectionKey, ProjectionRow>> {
    const rows: Partial<Record<ProjectionKey, ProjectionRow>> = {
      ...this.state.rows,
    };
    for (const patch of patches) {
      rows[patch.key] = { value: patch.value, seq };
    }
    return rows;
  }

  addPending(clientMessageId: string, text: string): void {
    if (this.state.pending.some((item) => item.clientMessageId === clientMessageId)) {
      return;
    }
    this.update({
      pending: [
        ...this.state.pending,
        { clientMessageId, text, state: "sending", afterSeq: this.state.cursor },
      ],
    });
  }

  markAccepted(clientMessageId: string): void {
    this.update({
      pending: this.state.pending.map((item) =>
        item.clientMessageId === clientMessageId
          ? { ...item, state: "accepted" }
          : item,
      ),
    });
  }

  markFailed(clientMessageId: string, error: string): void {
    this.update({
      pending: this.state.pending.map((item) =>
        item.clientMessageId === clientMessageId
          ? { ...item, state: "failed", error }
          : item,
      ),
    });
  }

  clearFailed(): void {
    this.update({
      pending: this.state.pending.filter((item) => item.state !== "failed"),
    });
  }

  private reconcilePending(): void {
    if (this.state.pending.length === 0) return;
    const row = this.state.rows.transcript;
    if (row === undefined) return; // no transcript projection yet: echoes stay
    const transcript = row.value as TranscriptView | undefined;
    if (!transcript || !Array.isArray(transcript.messages)) {
      // A malformed transcript cannot retire echoes. Leave an explicit trace
      // and keep them; the next valid view or baseline reconciles them.
      console.warn(
        "[harness] transcript view is malformed; pending echoes kept until a valid view arrives",
      );
      return;
    }
    const watermark = this.textFallbackWatermark;
    const retired = retirePendingEchoes(this.state.pending, transcript.messages, {
      ...(watermark !== null ? { watermark } : {}),
      onTextFallback: (seq) => {
        this.textFallbackWatermark =
          this.textFallbackWatermark === null
            ? seq
            : Math.max(this.textFallbackWatermark, seq);
      },
    });
    if (retired.size === 0) return;
    this.update({
      pending: this.state.pending.filter(
        (item) => !retired.has(item.clientMessageId),
      ),
    });
  }
}

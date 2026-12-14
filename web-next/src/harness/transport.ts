import {
  PROJECTION_KEYS,
  ProtocolViolation,
  decodeServerFrame,
  encodeClientFrame,
  type ItemFrame,
  type OpenFrame,
  type ServerErrorFrame,
} from "./contract";
import type { ProjectionStore } from "./store";

export type SocketLike = {
  send(data: string): void;
  close(): void;
  onopen: (() => void) | null;
  onmessage: ((event: { data: unknown }) => void) | null;
  onclose: (() => void) | null;
  onerror: (() => void) | null;
};

export type TransportOptions = {
  sessionId: string;
  streamId?: string;
  url?: string;
  createSocket?: (url: string) => SocketLike;
  fetchPage?: (url: string) => Promise<unknown>;
  setTimer?: (run: () => void, ms: number) => number;
  clearTimer?: (id: number) => void;
  acceptDelayMs?: number;
  reconnectDelays?: number[];
};

function defaultMuxUrl(): string {
  const protocol = window.location.protocol === "https:" ? "wss:" : "ws:";
  return `${protocol}//${window.location.host}/api/remote.mux`;
}

/**
 * Default repair-page fetcher. A non-2xx response is an explicit transport
 * failure instead of an unparseable body that looks like a bad frame; a 2xx
 * body still goes through the frame protocol validation untouched.
 */
export async function fetchPageJson(url: string): Promise<unknown> {
  const response = await fetch(url);
  if (!response.ok) {
    const status = response.statusText
      ? `${response.status} ${response.statusText}`
      : String(response.status);
    throw new Error(`repair page request failed with HTTP ${status}`);
  }
  return response.json();
}

export class MuxTransport {
  readonly store: ProjectionStore;
  private readonly options: Required<
    Pick<
      TransportOptions,
      "sessionId" | "streamId" | "url" | "setTimer" | "clearTimer"
    >
  > &
    TransportOptions;
  private readonly createSocket: (url: string) => SocketLike;
  private readonly fetchPage: (url: string) => Promise<unknown>;
  private socket: SocketLike | null = null;
  private disposed = false;
  private terminal = false;
  private attempt = 0;
  private reconnectTimer: number | null = null;
  private acceptTimer: number | null = null;
  private repairing = false;
  private repairEpoch = 0;
  private queue: ItemFrame[] = [];
  private dropNext = false;
  private resyncNeeded = false;

  constructor(store: ProjectionStore, options: TransportOptions) {
    this.store = store;
    this.createSocket =
      options.createSocket ??
      ((url) => new WebSocket(url) as unknown as SocketLike);
    this.fetchPage = options.fetchPage ?? fetchPageJson;
    this.options = {
      ...options,
      sessionId: options.sessionId,
      streamId: options.streamId ?? "st1",
      url: options.url ?? defaultMuxUrl(),
      setTimer:
        options.setTimer ??
        ((run, ms) => window.setTimeout(run, ms) as unknown as number),
      clearTimer:
        options.clearTimer ??
        ((id) => window.clearTimeout(id as unknown as number)),
      reconnectDelays: options.reconnectDelays ?? [500, 1000, 2000, 4000],
    };
  }

  connect(): void {
    if (this.terminal) return;
    const status = this.store.getState().status;
    if (status === "ended" || status === "error") return;
    this.disposed = false;
    if (this.socket !== null || this.reconnectTimer !== null) return;
    if (status !== "reconnecting") this.store.markConnecting();
    const socket = this.createSocket(this.options.url);
    this.socket = socket;
    socket.onopen = () => {
      if (this.socket !== socket) return;
      this.send({
        type: "open",
        streamId: this.options.streamId,
        sessionId: this.options.sessionId,
        afterSeq: this.resyncNeeded ? 0 : this.store.getState().cursor,
      });
    };
    socket.onmessage = (event) => {
      if (this.socket !== socket) return;
      this.handleMessage(event.data);
    };
    socket.onclose = () => {
      if (this.socket !== socket) return;
      this.handleClose();
    };
    socket.onerror = () => {};
  }

  private handleMessage(raw: unknown): void {
    let frame;
    try {
      const parsed =
        typeof raw === "string" ? JSON.parse(raw) : JSON.parse(String(raw));
      frame = decodeServerFrame(parsed);
    } catch (error) {
      this.fail(
        error instanceof Error ? error.message : "malformed server frame",
      );
      return;
    }
    if (frame.type === "open") return this.handleOpen(frame);
    if (frame.type === "item") return this.handleItem(frame);
    if (frame.type === "end") return this.handleEnd(frame.reason, frame.generation);
    this.handleError(frame);
  }

  private handleOpen(frame: OpenFrame): void {
    if (this.disposed || this.terminal) return;
    if (this.acceptTimer !== null) {
      this.options.clearTimer(this.acceptTimer);
      this.acceptTimer = null;
    }
    this.invalidateRepair();
    const state = this.store.getState();
    if (state.status === "ended" || state.status === "error") return;
    const pending = this.store.pendingBaselineFrame;
    const knownGeneration =
      pending !== null ? pending.generation : state.generation;
    if (frame.generation < knownGeneration) {
      this.fail("baseline generation is stale");
      return;
    }
    if (frame.generation === knownGeneration) {
      this.fail("server re-opened the current generation");
      return;
    }
    try {
      this.store.proposeBaseline(frame);
    } catch (error) {
      this.fail(error instanceof Error ? error.message : "bad baseline");
      return;
    }
    this.attempt = 0;
    const delay = this.options.acceptDelayMs ?? 0;
    if (delay > 0) {
      this.acceptTimer = this.options.setTimer(() => {
        this.acceptTimer = null;
        this.acceptNow();
      }, delay);
    } else {
      this.acceptNow();
    }
  }

  private acceptNow(): void {
    if (this.acceptTimer !== null) {
      this.options.clearTimer(this.acceptTimer);
      this.acceptTimer = null;
    }
    if (this.disposed || this.terminal) return;
    if (this.store.getState().status !== "awaiting_accept") return;
    const baseline = this.store.pendingBaselineFrame;
    if (baseline === null) return;
    try {
      this.store.acceptBaseline();
      this.resyncNeeded = false;
      this.terminal = false;
      this.send({
        type: "accept",
        streamId: baseline.streamId,
        generation: baseline.generation,
        seq: baseline.seq,
      });
    } catch (error) {
      this.fail(error instanceof Error ? error.message : "baseline rejected");
    }
  }

  private handleItem(frame: ItemFrame): void {
    if (this.dropNext) {
      this.dropNext = false;
      return;
    }
    if (this.repairing) {
      this.queue.push(frame);
      return;
    }
    this.applyOrRepair(frame);
  }

  private applyOrRepair(frame: ItemFrame): void {
    const state = this.store.getState();
    if (frame.generation < state.generation) return;
    if (frame.generation > state.generation) {
      this.fail("item generation is ahead of the connection");
      return;
    }
    let result;
    try {
      result = this.store.applyItem(frame);
    } catch (error) {
      this.fail(error instanceof Error ? error.message : "item rejected");
      return;
    }
    if (result === "gap") void this.requestRepair();
  }

  private async requestRepair(): Promise<void> {
    if (this.repairing) return;
    this.repairing = true;
    const epoch = ++this.repairEpoch;
    this.store.markRepairing();
    const state = this.store.getState();
    const params = new URLSearchParams({
      streamId: this.options.streamId,
      generation: String(state.generation),
      afterSeq: String(state.cursor),
      keys: PROJECTION_KEYS.join(","),
    });
    const url = `/api/harness/sessions/${encodeURIComponent(
      this.options.sessionId,
    )}/pages?${params.toString()}`;
    try {
      const page = decodeServerFrame(await this.fetchPage(url));
      if (page.type !== "item" || !page.repair) {
        throw new ProtocolViolation("repair endpoint did not return a repair item");
      }
      if (epoch !== this.repairEpoch) return;
      const current = this.store.getState();
      if (current.status !== "repairing") return;
      if (page.generation !== current.generation) return;
      this.store.applyRepair(page);
      this.repairing = false;
      this.drainQueue();
    } catch (error) {
      if (epoch !== this.repairEpoch) return;
      this.repairing = false;
      this.fail(
        error instanceof Error ? error.message : "repair page was rejected",
      );
    }
  }

  private invalidateRepair(): void {
    this.repairEpoch += 1;
    this.repairing = false;
    this.queue = [];
  }

  private drainQueue(): void {
    while (this.queue.length > 0) {
      const frame = this.queue.shift() as ItemFrame;
      const state = this.store.getState();
      if (frame.generation < state.generation) continue;
      if (frame.generation > state.generation) {
        this.fail("queued item generation is ahead of the connection");
        return;
      }
      if (frame.seq <= state.cursor) continue;
      if (frame.seq === state.cursor + 1) {
        try {
          this.store.applyItem(frame);
        } catch (error) {
          this.fail(error instanceof Error ? error.message : "item rejected");
          return;
        }
        continue;
      }
      this.queue.unshift(frame);
      void this.requestRepair();
      return;
    }
  }

  private handleEnd(reason: string, generation: number): void {
    const state = this.store.getState();
    const pending = this.store.pendingBaselineFrame;
    const knownGeneration =
      pending !== null ? pending.generation : state.generation;
    if (generation < knownGeneration) return;
    if (generation > knownGeneration) {
      this.fail("end frame generation is ahead of the connection");
      return;
    }
    if (reason === "carrier-lost") {
      this.closeSocket();
      this.handleClose();
      return;
    }
    if (reason === "resync") {
      // The server ended this stream because its read model shrank. Reconnect
      // for a fresh baseline; the baseline may rewind the cursor.
      if (this.acceptTimer !== null) {
        this.options.clearTimer(this.acceptTimer);
        this.acceptTimer = null;
      }
      this.invalidateRepair();
      this.resyncNeeded = true;
      this.store.markResync();
      this.attempt = 0;
      this.closeSocket();
      this.handleClose();
      return;
    }
    if (this.acceptTimer !== null) {
      this.options.clearTimer(this.acceptTimer);
      this.acceptTimer = null;
    }
    this.invalidateRepair();
    this.terminal = true;
    this.store.end(reason);
    this.closeSocket();
  }

  private handleError(frame: ServerErrorFrame): void {
    const state = this.store.getState();
    const pending = this.store.pendingBaselineFrame;
    const knownGeneration =
      pending !== null ? pending.generation : state.generation;
    if (
      frame.error.code === "STALE_CURSOR" &&
      pending === null &&
      !this.resyncNeeded &&
      (state.status === "connecting" || state.status === "reconnecting")
    ) {
      // The server's read model shrank while we were away: retry the open
      // with a fresh baseline instead of failing the carrier permanently.
      this.resyncNeeded = true;
      this.invalidateRepair();
      this.store.markResync();
      this.attempt = 0;
      this.closeSocket();
      this.handleClose();
      return;
    }
    // An error without a stream is connection-level: it has no generation to
    // compare against (the contract defaults it to 0) and must fail the
    // carrier rather than be silently dropped as a stale generation.
    if (frame.streamId !== "") {
      if (frame.generation < knownGeneration) return;
      if (frame.generation > knownGeneration) {
        this.fail("error frame generation is ahead of the connection");
        return;
      }
    }
    this.fail(`${frame.error.code}: ${frame.error.message}`);
  }

  private fail(message: string): void {
    if (this.acceptTimer !== null) {
      this.options.clearTimer(this.acceptTimer);
      this.acceptTimer = null;
    }
    this.invalidateRepair();
    this.terminal = true;
    this.store.fail(message);
    this.closeSocket();
  }

  private handleClose(): void {
    this.socket = null;
    if (this.acceptTimer !== null) {
      this.options.clearTimer(this.acceptTimer);
      this.acceptTimer = null;
    }
    this.invalidateRepair();
    if (this.disposed || this.terminal) return;
    const status = this.store.getState().status;
    if (status === "ended" || status === "error") return;
    if (this.reconnectTimer !== null) return;
    this.store.markReconnecting();
    const delays = this.options.reconnectDelays ?? [500, 1000, 2000, 4000];
    const delay = delays[Math.min(this.attempt, delays.length - 1)];
    this.attempt += 1;
    this.reconnectTimer = this.options.setTimer(() => {
      this.reconnectTimer = null;
      this.connect();
    }, delay);
  }

  dispose(): void {
    this.disposed = true;
    this.invalidateRepair();
    if (this.acceptTimer !== null) {
      this.options.clearTimer(this.acceptTimer);
      this.acceptTimer = null;
    }
    if (this.reconnectTimer !== null) {
      this.options.clearTimer(this.reconnectTimer);
      this.reconnectTimer = null;
    }
    this.closeSocket();
  }

  private closeSocket(): void {
    const socket = this.socket;
    this.socket = null;
    if (socket === null) return;
    socket.onclose = null;
    socket.onmessage = null;
    socket.onerror = null;
    try {
      socket.close();
    } catch {
      // already closed
    }
  }

  private send(frame: Parameters<typeof encodeClientFrame>[0]): void {
    if (this.socket === null) return;
    try {
      this.socket.send(encodeClientFrame(frame));
    } catch {
      this.handleClose();
    }
  }

  debugDropNextItem(): void {
    this.dropNext = true;
  }

  debugClose(): void {
    this.closeSocket();
    this.handleClose();
  }

  debugDelayAccept(ms: number): void {
    this.options.acceptDelayMs = ms;
  }
}

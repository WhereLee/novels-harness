import { ProjectionStore } from "./store";
import { MuxTransport, type TransportOptions } from "./transport";

export type RuntimeOptions = Omit<
  TransportOptions,
  "sessionId"
> & {
  submitUrl?: string;
  cancelUrl?: string;
};

function newId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return crypto.randomUUID();
  }
  return `msg-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
}

async function errorDetail(response: Response): Promise<string> {
  let detail = response.statusText;
  try {
    const data = (await response.json()) as { detail?: string };
    if (data.detail) detail = data.detail;
  } catch {
    // keep the status text
  }
  return detail || "请求失败了。";
}

export class SessionRuntime {
  readonly sessionId: string;
  readonly store: ProjectionStore;
  readonly transport: MuxTransport;
  private readonly submitUrl: string;
  private readonly cancelUrl: string;

  constructor(sessionId: string, options: RuntimeOptions = {}) {
    this.sessionId = sessionId;
    this.store = new ProjectionStore(sessionId);
    this.submitUrl =
      options.submitUrl ??
      `/api/harness/sessions/${encodeURIComponent(sessionId)}/messages`;
    this.cancelUrl =
      options.cancelUrl ??
      `/api/harness/sessions/${encodeURIComponent(sessionId)}/cancel`;
    this.transport = new MuxTransport(this.store, {
      ...options,
      sessionId,
    });
  }

  connect(): void {
    this.transport.connect();
  }

  dispose(): void {
    this.transport.dispose();
  }

  async submit(text: string): Promise<void> {
    const clean = text.trim();
    if (!clean) return;
    const clientMessageId = newId();
    this.store.addPending(clientMessageId, clean);
    try {
      const response = await fetch(this.submitUrl, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: clean, clientMessageId }),
      });
      if (!response.ok) {
        throw new Error(await errorDetail(response));
      }
      this.store.markAccepted(clientMessageId);
    } catch (error) {
      this.store.markFailed(
        clientMessageId,
        error instanceof Error ? error.message : "发送失败了。",
      );
    }
  }

  async cancelTurn(): Promise<string | null> {
    try {
      const response = await fetch(this.cancelUrl, { method: "POST" });
      if (!response.ok) throw new Error(await errorDetail(response));
      return null;
    } catch (error) {
      // A failed stop must not freeze the live stream; surface it to the caller.
      return error instanceof Error ? error.message : "停止请求失败了。";
    }
  }

  dismissFailed(): void {
    this.store.clearFailed();
  }

  debugDropNextItem(): void {
    this.transport.debugDropNextItem();
  }

  debugClose(): void {
    this.transport.debugClose();
  }

  debugDelayAccept(ms: number): void {
    this.transport.debugDelayAccept(ms);
  }
}

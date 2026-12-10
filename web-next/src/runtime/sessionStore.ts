import type {
  Ask,
  CancelledPayload,
  ChatMessage,
  DonePayload,
  ErrorPayload,
  HarnessActiveTurn,
  HarnessSessionRow,
  HarnessTranscriptMessage,
  ProcessStep,
  SessionProjectionView,
} from "../types";

export type RuntimeActiveTurn = {
  turnId: string;
  question: string;
  status: string;
  statusText: string;
  text: string;
  reasoning: string;
  process: ProcessStep[];
  elapsedMs: number;
  lastEventSeq: number;
  startedAt: number;
};

export type SessionRuntimeState = {
  sessionId: string;
  projectionSeq: number;
  transcript: ChatMessage[];
  active: RuntimeActiveTurn | null;
  pendingAsk: Ask | null;
  sessionRow: HarnessSessionRow | null;
  cancelling: boolean;
  stoppedQuestion: string;
  retryQuestion: string;
  errorBanner: string;
};

export type SessionAction =
  | { type: "hydrate"; view: SessionProjectionView }
  | {
      type: "turn_started";
      sessionId: string;
      turnId: string;
      question: string;
      startedAt?: number;
    }
  | {
      type: "seed_active";
      text: string;
      elapsed: number;
      statusText?: string;
      lastEventSeq?: number;
    }
  | { type: "stream_status"; text: string }
  | { type: "stream_delta"; text: string }
  | { type: "stream_delta_reset" }
  | { type: "stream_reasoning"; text: string }
  | { type: "stream_process"; step: ProcessStep }
  | { type: "stream_elapsed"; elapsed: number }
  | {
      type: "turn_done";
      turnId: string;
      question: string;
      payload: DonePayload;
    }
  | {
      type: "turn_cancelled";
      turnId: string;
      question: string;
      text: string;
      payload?: CancelledPayload;
    }
  | {
      type: "turn_error";
      turnId: string;
      question: string;
      text: string;
      message: string;
      banner: string;
      payload?: ErrorPayload;
    }
  | { type: "stop_request" }
  | { type: "clear_error" }
  | { type: "reset"; sessionId?: string };

export function initialSessionState(sessionId = ""): SessionRuntimeState {
  return {
    sessionId,
    projectionSeq: -1,
    transcript: [],
    active: null,
    pendingAsk: null,
    sessionRow: null,
    cancelling: false,
    stoppedQuestion: "",
    retryQuestion: "",
    errorBanner: "",
  };
}

export function isStreaming(state: SessionRuntimeState): boolean {
  return state.active?.status === "running";
}

function activeFromProjection(
  active: HarnessActiveTurn | null,
): RuntimeActiveTurn | null {
  if (!active) return null;
  return {
    turnId: active.turn_id,
    question: active.question,
    status: active.status,
    statusText: active.status_text,
    text: active.text,
    reasoning: active.reasoning,
    process: active.process ?? [],
    elapsedMs: active.elapsed_ms,
    lastEventSeq: active.last_event_seq,
    startedAt: active.started_at,
  };
}

function messageContent(message: HarnessTranscriptMessage): string {
  const content = message.content ?? "";
  if (content) return content;
  if (message.status === "cancelled") return "（已停止）";
  if (message.status === "interrupted") return "（这一轮在服务重启时中断）";
  if (message.status === "error" || message.status === "failed") {
    return "（这次没有答完）";
  }
  return "";
}

export function projectionToTranscript(
  messages: HarnessTranscriptMessage[],
): ChatMessage[] {
  const out: ChatMessage[] = [];
  for (const message of messages) {
    if (message.role !== "user" && message.role !== "assistant") continue;
    // An ask turn is rendered by the ask card, not as a duplicate answer.
    if (message.role === "assistant" && message.status === "ask") continue;
    const content = messageContent(message);
    if (!content) continue;
    const terminal =
      message.status === "cancelled" ||
      message.status === "interrupted" ||
      message.status === "error" ||
      message.status === "failed";
    if (message.role === "assistant" && !terminal && !content.trim()) continue;
    out.push({
      id: message.id,
      role: message.role,
      content,
      citations: message.citations,
      status: message.status,
      error:
        message.status === "error" || message.status === "failed"
          ? true
          : undefined,
      errorDetail: message.error,
      staleCorpus: message.stale_corpus,
      observedSpans: message.observed_spans,
      process: message.process,
      reasoning: message.reasoning,
      elapsedMs: message.elapsed_ms,
      timings: message.timings,
      protocol: message.protocol,
      turnId: message.turn_id,
    });
  }
  return out;
}

function upsertProcess(
  current: ProcessStep[],
  step: ProcessStep,
): ProcessStep[] {
  const index = current.findIndex((item) => item.id === step.id);
  if (index < 0) return [...current, step];
  return current.map((item, itemIndex) =>
    itemIndex === index ? step : item,
  );
}

function appendTerminalMessages(
  state: SessionRuntimeState,
  question: string,
  turnId: string,
  assistant: ChatMessage | null,
): ChatMessage[] {
  const next = [...state.transcript, {
    id: `u-${turnId}`,
    role: "user" as const,
    content: question,
  }];
  if (assistant) next.push(assistant);
  return next;
}

export function sessionReducer(
  state: SessionRuntimeState,
  action: SessionAction,
): SessionRuntimeState {
  switch (action.type) {
    case "hydrate": {
      const view = action.view;
      const sameSession = state.sessionId === view.session.id;
      if (sameSession && view.seq < state.projectionSeq) return state;
      const projections = view.projections;
      const latest = projections.latestTurn;
      const active = activeFromProjection(projections.activeTurn);
      const interrupted = latest?.status === "interrupted";
      return {
        ...state,
        sessionId: view.session.id,
        projectionSeq: view.seq,
        transcript: projectionToTranscript(projections.transcript.messages),
        active:
          active ??
          (sameSession &&
          isStreaming(state) &&
          state.active?.status === "running"
            ? state.active
            : null),
        pendingAsk: projections.pendingAsk ?? null,
        sessionRow: projections.sessionList,
        cancelling: false,
        stoppedQuestion:
          latest?.status === "cancelled" ? latest.question : "",
        retryQuestion:
          latest && ["error", "failed", "interrupted"].includes(latest.status)
            ? latest.question
            : "",
        errorBanner: interrupted
          ? "上一轮在服务重启时中断，可以重试。"
          : "",
      };
    }
    case "turn_started":
      return {
        ...state,
        sessionId: action.sessionId,
        active: {
          turnId: action.turnId,
          question: action.question,
          status: "running",
          statusText: "在翻书",
          text: "",
          reasoning: "",
          process: [],
          elapsedMs: 0,
          lastEventSeq: 0,
          startedAt: action.startedAt ?? Date.now(),
        },
        pendingAsk: null,
        cancelling: false,
        stoppedQuestion: "",
        retryQuestion: "",
        errorBanner: "",
      };
    case "seed_active":
      if (!state.active) return state;
      return {
        ...state,
        active: {
          ...state.active,
          text: action.text,
          elapsedMs: action.elapsed,
          statusText: action.statusText || state.active.statusText,
          lastEventSeq: action.lastEventSeq ?? state.active.lastEventSeq,
        },
      };
    case "stream_status":
      if (!state.active) return state;
      return {
        ...state,
        active: { ...state.active, statusText: action.text },
      };
    case "stream_delta":
      if (!state.active) return state;
      return {
        ...state,
        active: { ...state.active, text: state.active.text + action.text },
      };
    case "stream_delta_reset":
      if (!state.active) return state;
      return { ...state, active: { ...state.active, text: "" } };
    case "stream_reasoning":
      if (!state.active) return state;
      return {
        ...state,
        active: {
          ...state.active,
          reasoning: state.active.reasoning + action.text,
        },
      };
    case "stream_process":
      if (!state.active) return state;
      return {
        ...state,
        active: {
          ...state.active,
          process: upsertProcess(state.active.process, action.step),
        },
      };
    case "stream_elapsed":
      if (!state.active) return state;
      return {
        ...state,
        active: { ...state.active, elapsedMs: action.elapsed },
      };
    case "turn_done": {
      const payload = action.payload;
      const assistant: ChatMessage = {
        id: `a-${action.turnId}`,
        role: "assistant",
        content: payload.answer || "（这次没有返回内容）",
        citations: payload.citations,
        observedSpans: payload.observed_spans,
        status: payload.status,
        process: payload.process,
        reasoning: payload.reasoning,
        elapsedMs: payload.elapsed_ms,
        timings: payload.timings,
        protocol: payload.protocol,
        turnId: payload.turn_id ?? action.turnId,
      };
      const onlyAsk = Boolean(payload.ask && !payload.answer);
      return {
        ...state,
        transcript: appendTerminalMessages(
          state,
          action.question,
          action.turnId,
          onlyAsk ? null : assistant,
        ),
        active: null,
        pendingAsk: payload.ask ?? null,
        cancelling: false,
        stoppedQuestion: "",
        retryQuestion: "",
        errorBanner: "",
      };
    }
    case "turn_cancelled": {
      const combined = action.text.trim();
      const content = combined
        ? `${combined}\n\n（已停止，未完成）`
        : "（已停止）";
      return {
        ...state,
        transcript: appendTerminalMessages(state, action.question, action.turnId, {
          id: `a-${action.turnId}`,
          role: "assistant",
          content,
          status: "cancelled",
          process: action.payload?.process,
          reasoning: action.payload?.reasoning,
        }),
        active: null,
        pendingAsk: null,
        cancelling: false,
        stoppedQuestion: action.question,
        retryQuestion: "",
        errorBanner: "",
      };
    }
    case "turn_error": {
      const content = action.text.trim() || "（这次没有答完）";
      return {
        ...state,
        transcript: appendTerminalMessages(state, action.question, action.turnId, {
          id: `a-${action.turnId}`,
          role: "assistant",
          content,
          status: "error",
          error: true,
          errorDetail:
            action.payload?.detail || action.message || action.banner,
          process: action.payload?.process,
          reasoning: action.payload?.reasoning,
        }),
        active: null,
        pendingAsk: null,
        cancelling: false,
        stoppedQuestion: "",
        retryQuestion: action.question,
        errorBanner: action.banner,
      };
    }
    case "stop_request":
      return { ...state, cancelling: true };
    case "clear_error":
      return { ...state, errorBanner: "", retryQuestion: "" };
    case "reset":
      return initialSessionState(action.sessionId ?? state.sessionId);
    default:
      return state;
  }
}

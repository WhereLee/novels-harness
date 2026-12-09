import { useCallback, useEffect, useReducer, useRef } from "react";
import { cancelSession, resumeTurnStream, streamMessage } from "../../api";
import type { StreamEvent } from "../../api";
import type { DonePayload, ErrorPayload, ProcessStep } from "../../types";

type State = {
  streaming: boolean;
  cancelling: boolean;
  question: string;
  status: string;
  text: string;
  narration: string;
  reasoning: string;
  process: ProcessStep[];
  elapsed: number;
};

type Action =
  | { type: "start"; question: string }
  | { type: "status"; text: string }
  | { type: "delta"; text: string }
  | { type: "commit_narration" }
  | { type: "reset_text" }
  | { type: "reset_narration" }
  | { type: "reasoning"; text: string }
  | { type: "process"; step: ProcessStep }
  | { type: "heartbeat"; elapsed: number }
  | { type: "stop_request" }
  | { type: "clear" };

const initial: State = {
  streaming: false,
  cancelling: false,
  question: "",
  status: "",
  text: "",
  narration: "",
  reasoning: "",
  process: [],
  elapsed: 0,
};

export type TerminalSnapshot = {
  kind: "done" | "cancelled" | "error";
  question: string;
  text: string;
  narration: string;
  done?: DonePayload;
  error?: ErrorPayload;
  message?: string;
};

function upsertProcess(
  current: ProcessStep[],
  step: ProcessStep,
): ProcessStep[] {
  const index = current.findIndex((item) => item.id === step.id);
  if (index < 0) return [...current, step];
  return current.map((item, itemIndex) => (itemIndex === index ? step : item));
}

function reducer(state: State, action: Action): State {
  switch (action.type) {
    case "start":
      return {
        ...initial,
        streaming: true,
        question: action.question,
        status: "在翻书",
      };
    case "status":
      return { ...state, status: action.text };
    case "delta":
      return { ...state, text: state.text + action.text };
    case "commit_narration": {
      const text = state.text.trim();
      if (!text) return state;
      return {
        ...state,
        narration: state.narration ? `${state.narration}\n\n${text}` : text,
        text: "",
      };
    }
    case "reset_text":
      return { ...state, text: "" };
    case "reset_narration":
      return { ...state, narration: "" };
    case "reasoning":
      return { ...state, reasoning: state.reasoning + action.text };
    case "process":
      return {
        ...state,
        process: upsertProcess(state.process, action.step),
      };
    case "heartbeat":
      return { ...state, elapsed: action.elapsed };
    case "stop_request":
      return { ...state, cancelling: true };
    case "clear":
      return initial;
    default:
      return state;
  }
}

type ActiveTurn = {
  sessionId: string;
  turnId: string;
  lastEventId: number;
};

type Options = {
  onSettled: (snapshot: TerminalSnapshot) => void;
};

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export function useTurnStream({ onSettled }: Options) {
  const [state, dispatch] = useReducer(reducer, initial);
  const abortRef = useRef<AbortController | null>(null);
  const activeRef = useRef<ActiveTurn | null>(null);
  const settledRef = useRef(onSettled);
  const liveRef = useRef({ question: "", text: "", narration: "" });

  useEffect(() => {
    settledRef.current = onSettled;
  }, [onSettled]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      activeRef.current = null;
    };
  }, []);

  const start = useCallback(
    async (sessionId: string, question: string, narration: boolean) => {
      if (activeRef.current) return;
    const turnId =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID()
        : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    const controller = new AbortController();
    abortRef.current = controller;
    const active: ActiveTurn = { sessionId, turnId, lastEventId: 0 };
    activeRef.current = active;
    liveRef.current = { question, text: "", narration: "" };
    dispatch({ type: "start", question });

    const finish = (
      snapshot: Omit<TerminalSnapshot, "question" | "text" | "narration">,
    ) => {
      settledRef.current({
        ...snapshot,
        question,
        text: liveRef.current.text,
        narration: liveRef.current.narration,
      });
      dispatch({ type: "clear" });
    };

    let terminal = false;
    const handleEvent = (event: StreamEvent) => {
      if (event.id && event.id > active.lastEventId) {
        active.lastEventId = event.id;
      }
      if (controller.signal.aborted || terminal) return;
      switch (event.kind) {
        case "status":
          dispatch({ type: "status", text: event.data.message });
          break;
        case "delta":
          liveRef.current.text += event.data.text;
          dispatch({ type: "delta", text: event.data.text });
          break;
        case "narration_commit": {
          const text = liveRef.current.text.trim();
          if (text) {
            liveRef.current.narration = liveRef.current.narration
              ? `${liveRef.current.narration}\n\n${text}`
              : text;
            liveRef.current.text = "";
          }
          dispatch({ type: "commit_narration" });
          break;
        }
        case "delta_reset":
          liveRef.current.text = "";
          dispatch({ type: "reset_text" });
          break;
        case "reasoning":
          dispatch({ type: "reasoning", text: event.data.text });
          break;
        case "process":
          dispatch({ type: "process", step: event.data.step });
          break;
        case "heartbeat":
          dispatch({ type: "heartbeat", elapsed: event.data.elapsed_ms });
          break;
        case "done":
          terminal = true;
          finish({ kind: "done", done: event.data });
          break;
        case "cancelled":
          terminal = true;
          finish({ kind: "cancelled" });
          break;
        case "error":
          terminal = true;
          finish({ kind: "error", error: event.data });
          break;
      }
    };

    try {
      let attempt = 0;
      let resumed = false;
      while (!terminal) {
        try {
          const result = resumed
            ? await resumeTurnStream(
                sessionId,
                turnId,
                active.lastEventId,
                controller.signal,
                handleEvent,
              )
            : await streamMessage(
                sessionId,
                question,
                turnId,
                active.lastEventId,
                narration,
                controller.signal,
                handleEvent,
              );
          if (result.terminal) {
            terminal = true;
            break;
          }
          throw new Error("连接中断了，请重试。");
        } catch (exc) {
          if (controller.signal.aborted) throw exc;
          if (terminal) break;
          if (exc instanceof Error && exc.message === "TURN_NOT_FOUND") {
            liveRef.current.text = "";
            liveRef.current.narration = "";
            dispatch({ type: "reset_text" });
            dispatch({ type: "reset_narration" });
            active.lastEventId = 0;
            resumed = false;
            continue;
          }
          if (
            exc instanceof Error &&
            /正在处理中|turn_id 已|消息不能为空|turn_id 格式/.test(exc.message)
          ) {
            throw exc;
          }
          attempt += 1;
          if (attempt > 3) throw exc;
          dispatch({ type: "status", text: "正在重连…" });
          await sleep(Math.min(1000 * attempt, 4000));
          resumed = true;
        }
      }
    } catch (exc) {
      if (controller.signal.aborted) return;
      finish({
        kind: "error",
        message:
          exc instanceof Error && exc.message !== "Failed to fetch"
            ? exc.message
            : "连接断了。你的消息还在，可以重试。",
      });
    } finally {
      abortRef.current = null;
      if (activeRef.current === active) activeRef.current = null;
    }
  }, []);

  const finishLocalError = useCallback((message: string) => {
    settledRef.current({
      kind: "error",
      question: liveRef.current.question,
      text: liveRef.current.text,
      narration: liveRef.current.narration,
      message,
    });
    dispatch({ type: "clear" });
  }, []);

  const stop = useCallback(async () => {
    const active = activeRef.current;
    if (!active) return;
    dispatch({ type: "stop_request" });
    try {
      await cancelSession(active.sessionId);
    } catch (exc) {
      finishLocalError(exc instanceof Error ? exc.message : "停止请求失败了。");
    }
  }, [finishLocalError]);

  const clear = useCallback(() => {
    dispatch({ type: "clear" });
  }, []);

  return { state, start, stop, clear };
}

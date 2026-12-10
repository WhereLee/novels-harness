import { useCallback, useEffect, useReducer, useRef } from "react";
import { cancelSession, resumeTurnStream, streamMessage } from "../api";
import type { StreamEvent } from "../api";
import { errorText } from "../lib/errors";
import type {
  CancelledPayload,
  DonePayload,
  ErrorPayload,
  SessionProjectionView,
} from "../types";
import {
  initialSessionState,
  isStreaming,
  sessionReducer,
} from "./sessionStore";

export type TerminalSnapshot = {
  kind: "done" | "cancelled" | "error";
  question: string;
  text: string;
  done?: DonePayload;
  error?: ErrorPayload;
  message?: string;
};

type ActiveTurn = {
  sessionId: string;
  turnId: string;
  lastEventId: number;
};

type StartOptions = {
  post?: boolean;
  turnId?: string;
  lastEventId?: number;
  seed?: {
    text: string;
    elapsedMs: number;
    status?: string;
    startedAt?: string | number;
    lastEventId?: number;
  };
};

type Options = {
  onSettled: (snapshot: TerminalSnapshot) => void;
};

function sleep(ms: number): Promise<void> {
  return new Promise((resolve) => window.setTimeout(resolve, ms));
}

export function useSessionRuntime({ onSettled }: Options) {
  const [state, dispatch] = useReducer(
    sessionReducer,
    undefined,
    () => initialSessionState(),
  );
  const abortRef = useRef<AbortController | null>(null);
  const activeRef = useRef<ActiveTurn | null>(null);
  const settledRef = useRef(onSettled);
  const liveRef = useRef({ question: "", text: "" });
  const streaming = isStreaming(state);
  const activeStartedAt = state.active?.startedAt ?? 0;
  const activeStatus = state.active?.status ?? "";

  useEffect(() => {
    settledRef.current = onSettled;
  }, [onSettled]);

  useEffect(() => {
    if (activeStatus !== "running" || !activeStartedAt) return;
    const timer = window.setInterval(() => {
      dispatch({
        type: "stream_elapsed",
        elapsed: Math.max(0, Date.now() - activeStartedAt),
      });
    }, 1000);
    return () => window.clearInterval(timer);
  }, [activeStartedAt, activeStatus]);

  useEffect(() => {
    return () => {
      abortRef.current?.abort();
      activeRef.current = null;
    };
  }, []);

  const start = useCallback(
    async (
      sessionId: string,
      question: string,
      options: StartOptions = {},
    ) => {
      if (activeRef.current) return;
      const turnId =
        options.turnId ??
        (typeof crypto !== "undefined" && crypto.randomUUID
          ? crypto.randomUUID()
          : `${Date.now().toString(36)}-${Math.random()
              .toString(36)
              .slice(2)}`);
      const controller = new AbortController();
      abortRef.current = controller;
      const active: ActiveTurn = {
        sessionId,
        turnId,
        lastEventId: options.lastEventId ?? 0,
      };
      activeRef.current = active;
      liveRef.current = {
        question,
        text: options.seed?.text ?? "",
      };
      const seedStart = options.seed?.startedAt;
      const parsedStart =
        typeof seedStart === "number"
          ? seedStart
          : seedStart
            ? Date.parse(seedStart)
            : Number.NaN;
      dispatch({
        type: "turn_started",
        sessionId,
        turnId,
        question,
        startedAt: Number.isFinite(parsedStart)
          ? parsedStart
          : Date.now() - Math.max(0, options.seed?.elapsedMs ?? 0),
      });
      if (options.seed) {
        dispatch({
          type: "seed_active",
          text: options.seed.text,
          elapsed: options.seed.elapsedMs,
          statusText: options.seed.status,
          lastEventSeq: options.seed.lastEventId,
        });
      }

      const finish = (
        snapshot: Omit<TerminalSnapshot, "question" | "text">,
      ) => {
        settledRef.current({
          ...snapshot,
          question,
          text: liveRef.current.text,
        });
      };

      let terminal = false;
      const handleEvent = (event: StreamEvent) => {
        if (event.id && event.id > active.lastEventId) {
          active.lastEventId = event.id;
        }
        if (controller.signal.aborted || terminal) return;
        switch (event.kind) {
          case "status":
            dispatch({ type: "stream_status", text: event.data.message });
            break;
          case "delta":
            liveRef.current.text += event.data.text;
            dispatch({ type: "stream_delta", text: event.data.text });
            break;
          case "delta_reset":
            liveRef.current.text = "";
            dispatch({ type: "stream_delta_reset" });
            break;
          case "reasoning":
            dispatch({ type: "stream_reasoning", text: event.data.text });
            break;
          case "process":
            dispatch({ type: "stream_process", step: event.data.step });
            break;
          case "heartbeat":
            dispatch({
              type: "stream_elapsed",
              elapsed: event.data.elapsed_ms,
            });
            break;
          case "done": {
            terminal = true;
            const payload = event.data;
            dispatch({
              type: "turn_done",
              turnId: payload.turn_id ?? turnId,
              question,
              payload,
            });
            finish({ kind: "done", done: payload });
            break;
          }
          case "cancelled": {
            terminal = true;
            const payload = event.data as CancelledPayload;
            dispatch({
              type: "turn_cancelled",
              turnId,
              question,
              text: liveRef.current.text,
              payload,
            });
            finish({ kind: "cancelled" });
            break;
          }
          case "error": {
            terminal = true;
            const payload = event.data;
            dispatch({
              type: "turn_error",
              turnId,
              question,
              text: liveRef.current.text,
              message: payload.message,
              banner: errorText(
                payload,
                payload.message || "这次请求失败了，可以重试。",
              ),
              payload,
            });
            finish({ kind: "error", error: payload });
            break;
          }
        }
      };

      try {
        let attempt = 0;
        let resumed = options.post === false;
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
              if (options.post === false) {
                dispatch({
                  type: "turn_error",
                  turnId,
                  question,
                  text: liveRef.current.text,
                  message: "这一轮已经结束或中断，正在刷新会话。",
                  banner: "这一轮已经结束或中断，正在刷新会话。",
                });
                finish({
                  kind: "error",
                  message: "这一轮已经结束或中断，正在刷新会话。",
                });
                return;
              }
              liveRef.current.text = "";
              dispatch({ type: "stream_delta_reset" });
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
            dispatch({ type: "stream_status", text: "正在重连…" });
            await sleep(Math.min(1000 * attempt, 4000));
            resumed = true;
          }
        }
      } catch (exc) {
        if (controller.signal.aborted) return;
        const message =
          exc instanceof Error && exc.message !== "Failed to fetch"
            ? exc.message
            : "连接断了。你的消息还在，可以重试。";
        dispatch({
          type: "turn_error",
          turnId,
          question,
          text: liveRef.current.text,
          message,
          banner: message,
        });
        finish({ kind: "error", message });
      } finally {
        abortRef.current = null;
        if (activeRef.current === active) activeRef.current = null;
      }
    },
    [],
  );

  const attach = useCallback(
    (
      sessionId: string,
      turnId: string,
      question: string,
      seed: {
        text: string;
        elapsedMs: number;
        status?: string;
        startedAt?: string | number;
        lastEventId: number;
      },
    ) =>
      start(sessionId, question, {
        post: false,
        turnId,
        lastEventId: seed.lastEventId,
        seed,
      }),
    [start],
  );

  const stop = useCallback(async () => {
    const active = activeRef.current;
    if (!active) return;
    dispatch({ type: "stop_request" });
    try {
      await cancelSession(active.sessionId);
    } catch (exc) {
      const message =
        exc instanceof Error ? exc.message : "停止请求失败了。";
      dispatch({
        type: "turn_error",
        turnId: active.turnId,
        question: liveRef.current.question,
        text: liveRef.current.text,
        message,
        banner: message,
      });
      settledRef.current({
        kind: "error",
        question: liveRef.current.question,
        text: liveRef.current.text,
        message,
      });
    }
  }, []);

  const hydrate = useCallback((view: SessionProjectionView) => {
    dispatch({ type: "hydrate", view });
  }, []);

  const clearError = useCallback(() => {
    dispatch({ type: "clear_error" });
  }, []);

  const detach = useCallback(() => {
    abortRef.current?.abort();
    abortRef.current = null;
    activeRef.current = null;
    liveRef.current = { question: "", text: "" };
    dispatch({ type: "reset" });
  }, []);

  return {
    state,
    streaming,
    start,
    attach,
    stop,
    hydrate,
    clearError,
    detach,
  };
}

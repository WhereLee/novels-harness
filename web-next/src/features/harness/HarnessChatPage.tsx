import { useEffect, useMemo, useState } from "react";
import { useParams } from "react-router-dom";
import type { ConnectionStatus } from "../../harness/store";
import { useSessionRuntime } from "../../harness/useSessionRuntime";
import {
  activeTurn,
  assistantDraft,
  conversation,
  jobCatalogEntries,
  pendingAsk,
  renderWindow,
  sessionSummary,
  subagentChildren,
} from "../../harness/views";
import { JobsPanel } from "./JobsPanel";
import { SubagentPanel } from "./SubagentPanel";
import { isSendEnter } from "../chat/sendKey";

const STATUS_LABEL: Record<ConnectionStatus, string> = {
  connecting: "连接中",
  awaiting_accept: "同步中",
  live: "实时",
  repairing: "补缺中",
  reconnecting: "重连中",
  ended: "已结束",
  error: "连接失败",
};

type DebugApi = {
  dropNext: () => void;
  close: () => void;
  delayAccept: (ms: number) => void;
  state: () => unknown;
};

export function HarnessChatPage() {
  const { sessionId = "" } = useParams();
  const { runtime, state, submit, cancelTurn } = useSessionRuntime(sessionId);
  const [draft, setDraft] = useState("");

  const messages = useMemo(() => conversation(state), [state]);
  const windowed = useMemo(() => renderWindow(messages), [messages]);
  const children = useMemo(() => subagentChildren(state), [state]);
  const jobs = useMemo(() => jobCatalogEntries(state), [state]);
  const draftTurn = assistantDraft(state);
  const ask = pendingAsk(state);
  const summary = sessionSummary(state);
  const running = activeTurn(state) !== null;
  const canSubmit = state.status === "live" || state.status === "repairing";
  const canSend = canSubmit && !running && draft.trim().length > 0;
  const hasFailed = state.pending.some((item) => item.state === "failed");

  useEffect(() => {
    if (!import.meta.env.DEV) return;
    const holder = window as unknown as { __harnessDebug?: DebugApi };
    const api: DebugApi = {
      dropNext: () => runtime.debugDropNextItem(),
      close: () => runtime.debugClose(),
      delayAccept: (ms) => runtime.debugDelayAccept(ms),
      state: () => runtime.store.getState(),
    };
    holder.__harnessDebug = api;
    return () => {
      if (holder.__harnessDebug === api) delete holder.__harnessDebug;
    };
  }, [runtime]);

  const send = () => {
    const text = draft.trim();
    if (!text || !canSend) return;
    setDraft("");
    void submit(text);
  };

  return (
    <div
      className="harness-page"
      data-status={state.status}
      data-generation={state.generation}
      data-seq={state.cursor}
      data-repairs={state.repairs}
      data-message-count={messages.length}
      data-pending-count={state.pending.length}
      data-subagent-count={children.length}
    >
      <header className="harness-topbar">
        <div>
          <p className="harness-kicker">Harness projection runtime</p>
          <h1 className="harness-title">
            {summary?.title || `会话 ${sessionId || "未命名"}`}
          </h1>
        </div>
        <div className="harness-connection">
          <span className={`harness-chip harness-chip-${state.status}`}>
            {STATUS_LABEL[state.status]}
          </span>
          <span className="harness-meta">
            gen {state.generation} · seq {state.cursor} · repairs {state.repairs}
          </span>
        </div>
      </header>

      <div className="harness-body">
        <main className="harness-chat">
        <div className="harness-list" data-testid="harness-list">
          {windowed.hidden > 0 && (
            <div className="harness-hidden">
              更早的 {windowed.hidden} 条消息已折叠
            </div>
          )}
          {windowed.visible.map((message) => (
            <article
              key={message.id}
              className={`harness-message harness-${message.role}${
                message.pending ? " harness-pending" : ""
              }`}
              data-seq={message.seq ?? ""}
              data-message-id={message.id}
              data-role={message.role}
            >
              <div className="harness-role">
                {message.role === "user" ? "你" : "书"}
                {message.pending && (
                  <span className="harness-pending-tag">
                    {message.pendingState === "failed" ? "发送失败" : "发送中"}
                  </span>
                )}
              </div>
              <div className="harness-text">{message.text || "（空消息）"}</div>
            </article>
          ))}

          {draftTurn && (
            <article
              className="harness-message harness-assistant harness-draft"
              data-testid="harness-draft"
            >
              <div className="harness-role">书</div>
              <div className="harness-text">{draftTurn.text}</div>
              <div className="harness-draft-status">
                {draftTurn.status === "running" ? "正在生成…" : draftTurn.status}
              </div>
            </article>
          )}

          {ask && !draftTurn && (
            <div className="harness-ask">
              <p className="harness-ask-label">想先确认一下</p>
              <p>{ask.question}</p>
              {ask.options && ask.options.length > 0 && (
                <div className="harness-ask-options">
                  {ask.options.map((option) => (
                    <button
                      key={option}
                      type="button"
                      className="ghost-button"
                      disabled={!canSubmit || running}
                      onClick={() => void submit(option)}
                    >
                      {option}
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {(state.lastError || state.endReason) && (
          <div className="harness-banner" role="alert">
            {state.lastError
              ? state.lastError
              : `会话已结束（${state.endReason}）`}
          </div>
        )}

        {hasFailed && (
          <div className="harness-banner" role="alert">
            有一条消息发送失败了。
            <button
              type="button"
              className="ghost-button"
              onClick={() => runtime.dismissFailed()}
            >
              移除失败消息
            </button>
          </div>
        )}

        <div className="harness-composer">
          <textarea
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={(event) => {
              if (
                isSendEnter({
                  key: event.key,
                  shiftKey: event.shiftKey,
                  isComposing: event.nativeEvent.isComposing,
                })
              ) {
                event.preventDefault();
                send();
              }
            }}
            placeholder="问点什么…（Enter 发送，Shift+Enter 换行）"
            rows={2}
            aria-label="输入消息"
          />
          {running ? (
            <button
              type="button"
              className="ghost-button"
              onClick={() => void cancelTurn()}
            >
              停止
            </button>
          ) : (
            <button
              type="button"
              className="primary-button"
              onClick={send}
              disabled={!canSend}
            >
              发送
            </button>
          )}
        </div>

        <footer className="harness-footer">
          session {sessionId} · 事件 {state.cursor} · 消息{" "}
          {summary?.message_count ?? messages.length}
        </footer>
        </main>
        <div className="harness-asides">
          <SubagentPanel
            sessionId={sessionId}
            cursor={state.cursor}
            children={children}
          />
          <JobsPanel
            sessionId={sessionId}
            cursor={state.cursor}
            entries={jobs}
          />
        </div>
      </div>
    </div>
  );
}

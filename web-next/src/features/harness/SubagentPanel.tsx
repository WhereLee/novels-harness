import { useEffect, useMemo, useRef, useState } from "react";
import type { SubagentCatalogEntry } from "../../harness/contract";
import {
  fetchSubagents,
  interruptSubagent,
  sendSubagentMessage,
  type SubagentList,
} from "../../harness/subagentApi";
import { useSessionRuntime } from "../../harness/useSessionRuntime";
import { isSendEnter } from "../chat/sendKey";
import {
  conversation,
  mergeSubagentRows,
  renderWindow,
  subagentRunView,
  type SubagentPanelRow,
} from "../../harness/views";

function message(error: unknown): string {
  return error instanceof Error ? error.message : "请求失败了。";
}

function roleLabel(role: string): string {
  if (role === "user") return "输入";
  if (role === "tool") return "工具";
  return "子代理";
}

export function SubagentPanel({
  sessionId,
  cursor,
  children,
}: {
  sessionId: string;
  cursor: number;
  children: SubagentCatalogEntry[];
}) {
  const [list, setList] = useState<SubagentList | null>(null);
  const [selected, setSelected] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const signature = children.map((child) => `${child.childId}:${child.name}`).join(",");
  const seenCursor = useRef(cursor);
  const requestId = useRef(0);

  const refresh = () => {
    const current = ++requestId.current;
    fetchSubagents(sessionId)
      .then((value) => {
        if (current !== requestId.current) return;
        setList(value);
        setError(null);
      })
      .catch((reason: unknown) => {
        if (current !== requestId.current) return;
        setError(message(reason));
      });
  };

  useEffect(() => {
    let live = true;
    const current = ++requestId.current;
    fetchSubagents(sessionId)
      .then((value) => {
        if (live && current === requestId.current) setList(value);
      })
      .catch((reason: unknown) => {
        if (live && current === requestId.current) setError(message(reason));
      });
    return () => {
      live = false;
    };
  }, [sessionId, signature]);

  useEffect(() => {
    if (seenCursor.current === cursor) return;
    seenCursor.current = cursor;
    if (children.length === 0) return;
    const timer = setTimeout(refresh, 120);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cursor, sessionId]);

  const rows = useMemo(
    () => mergeSubagentRows(children, list),
    [children, list],
  );
  const selectedChild = rows.find((row) => row.childId === selected) ?? null;

  return (
    <aside
      className="harness-subagents"
      data-subagent-count={children.length}
      data-testid="subagent-panel"
    >
      <header className="harness-subagent-head">
        <span className="harness-kicker">子代理</span>
        <span className="harness-meta">
          {children.length}
          {list ? ` · 运行 ${list.running}/${list.limit}` : ""}
        </span>
        <button type="button" className="ghost-button" onClick={refresh}>
          刷新
        </button>
      </header>
      {error && (
        <div className="harness-banner" role="alert">
          {error}
        </div>
      )}
      <ul className="harness-subagent-list">
        {rows.map((row) => (
          <li key={row.childId}>
            <button
              type="button"
              className={`harness-subagent-row${selected === row.childId ? " harness-subagent-row-active" : ""}`}
              data-agent={row.name}
              data-status={row.status}
              aria-pressed={selected === row.childId}
              onClick={() => setSelected(row.childId)}
            >
              <span className="harness-subagent-name">{row.name}</span>
              <span className="harness-subagent-label">
                {row.label || row.mode}
              </span>
              <span className="harness-subagent-status">
                {row.status}
                {row.stopReason ? ` · ${row.stopReason}` : ""}
              </span>
            </button>
          </li>
        ))}
        {rows.length === 0 && (
          <li className="harness-subagent-empty">还没有子代理</li>
        )}
      </ul>
      {selectedChild && (
        <SubagentChildPane
          key={selectedChild.childId}
          sessionId={sessionId}
          child={selectedChild}
          onChanged={refresh}
          onClose={() => setSelected(null)}
        />
      )}
    </aside>
  );
}

function SubagentChildPane({
  sessionId,
  child,
  onChanged,
  onClose,
}: {
  sessionId: string;
  child: SubagentPanelRow;
  onChanged: () => void;
  onClose: () => void;
}) {
  const { state } = useSessionRuntime(child.childId);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [note, setNote] = useState<string | null>(null);
  const messages = useMemo(() => conversation(state), [state]);
  const windowed = useMemo(() => renderWindow(messages, 60), [messages]);
  const run = subagentRunView(state);
  const status = run?.status ?? "idle";
  const stopReason = run?.stopReason ?? null;

  const send = () => {
    const text = draft.trim();
    if (!text || busy) return;
    setBusy(true);
    setNote(null);
    sendSubagentMessage(sessionId, child.name, text, "steer")
      .then(() => {
        setDraft("");
        onChanged();
      })
      .catch((reason: unknown) => setNote(message(reason)))
      .finally(() => setBusy(false));
  };

  const stop = () => {
    if (busy) return;
    setBusy(true);
    setNote(null);
    interruptSubagent(sessionId, child.name)
      .then(() => {
        setNote("已请求停止");
        onChanged();
      })
      .catch((reason: unknown) => setNote(message(reason)))
      .finally(() => setBusy(false));
  };

  return (
    <section
      className="harness-subagent-pane"
      data-testid="subagent-pane"
      data-child={child.childId}
      data-run-status={status}
    >
      <header className="harness-subagent-pane-head">
        <strong>{child.name}</strong>
        <span className="harness-chip" data-stop-reason={stopReason ?? ""}>
          {status}
          {stopReason ? ` · ${stopReason}` : ""}
        </span>
        {run?.interrupted && <span className="harness-chip">interrupted</span>}
        <button type="button" className="ghost-button" onClick={onClose}>
          关闭
        </button>
      </header>
      <div
        className="harness-subagent-transcript"
        data-testid="subagent-transcript"
        data-message-count={messages.length}
      >
        {windowed.hidden > 0 && (
          <div className="harness-hidden">
            更早的 {windowed.hidden} 条消息已折叠
          </div>
        )}
        {windowed.visible.map((item) => (
          <article
            key={item.id}
            className={`harness-message harness-${item.role}`}
            data-seq={item.seq ?? ""}
          >
            <div className="harness-role">{roleLabel(item.role)}</div>
            <div className="harness-text">{item.text || "（空消息）"}</div>
          </article>
        ))}
        {(state.status === "connecting" || state.status === "reconnecting") && (
          <div className="harness-meta">连接：{state.status}</div>
        )}
      </div>
      {note && (
        <div className="harness-banner" role="alert">
          {note}
        </div>
      )}
      <div className="harness-subagent-composer">
        <input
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
          placeholder="给子代理发消息…"
          aria-label="子代理消息"
        />
        <button
          type="button"
          className="primary-button"
          onClick={send}
          disabled={busy || draft.trim().length === 0}
        >
          发送
        </button>
        <button
          type="button"
          className="ghost-button"
          onClick={stop}
          disabled={busy || status !== "running"}
        >
          停止
        </button>
      </div>
    </section>
  );
}

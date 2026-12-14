import { useMemo, useState } from "react";
import type { BookRecord, SessionSummary } from "../../types";
import { formatRelative } from "../../lib/format";
import { PlusIcon } from "../../ui/icons";
import { groupSessions, visibleSessions } from "./sessions";

type Props = {
  book: BookRecord;
  sessions: SessionSummary[];
  activeId?: string;
  onSelect: (session: SessionSummary) => void;
  onNew: () => void;
  onDelete?: (session: SessionSummary) => void;
  busy?: boolean;
};

export function SessionSidebar({
  book,
  sessions,
  activeId,
  onSelect,
  onNew,
  onDelete,
  busy = false,
}: Props) {
  const [query, setQuery] = useState("");

  const groups = useMemo(
    () => groupSessions(visibleSessions(sessions, query)),
    [sessions, query],
  );

  return (
    <>
      <div className="sidebar-book">
        <p className="sidebar-kicker">正在读</p>
        <h2 className="sidebar-title">{book.title}</h2>
        <p className="sidebar-meta">
          {book.author || "作者未填"} · {book.chapter_count} 节
        </p>
      </div>

      <div className="sidebar-actions">
        <button className="primary-button" onClick={onNew} disabled={busy}>
          <PlusIcon width={14} height={14} />
          新对话
        </button>
      </div>

      <div style={{ padding: "0 12px" }}>
        <input
          className="field-input"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="找一段对话"
          aria-label="搜索会话"
          style={{ padding: "7px 10px", fontSize: 12 }}
        />
      </div>

      <div className="session-scroll">
        {groups.length === 0 ? (
          <p className="sidebar-foot">
            还没有聊过。问第一个问题，或者从下面的问题开始。
          </p>
        ) : (
          groups.map(([label, items]) => (
            <section className="session-group" key={label}>
              <h3 className="session-group-label">{label}</h3>
              <div>
                {items.map((session) => (
                  <div className="session-row-wrap" key={session.id}>
                    <button
                      className={`session-row ${
                        session.id === activeId ? "is-active" : ""
                      }`}
                      onClick={() => onSelect(session)}
                    >
                      <span className="session-row-title">
                        {session.title || "新对话"}
                      </span>
                      <span className="session-row-meta">
                        <span
                          className={
                            session.active_turn_id ? "session-live" : ""
                          }
                        >
                          {session.active_turn_id
                            ? "正在回答"
                            : `${session.answered_count ?? session.message_count} 轮`}
                        </span>
                        <span>{formatRelative(session.updated_at)}</span>
                      </span>
                    </button>
                    {onDelete ? (
                      <button
                        type="button"
                        className="session-delete"
                        aria-label={`删除会话：${session.title || "新对话"}`}
                        title="删除会话"
                        onClick={(event) => {
                          event.stopPropagation();
                          onDelete(session);
                        }}
                      >
                        ×
                      </button>
                    ) : null}
                  </div>
                ))}
              </div>
            </section>
          ))
        )}
      </div>

      <div className="sidebar-foot">
        引用都回到原文；没有引用会明确标出。
      </div>
    </>
  );
}

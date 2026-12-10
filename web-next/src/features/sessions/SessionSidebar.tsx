import { useMemo, useState } from "react";
import type { BookRecord, SessionMeta } from "../../types";
import { formatRelative, groupLabel } from "../../lib/format";
import { PlusIcon } from "../../ui/icons";

type Props = {
  book: BookRecord;
  sessions: SessionMeta[];
  activeId?: string;
  onSelect: (session: SessionMeta) => void;
  onNew: () => void;
  onDelete?: (session: SessionMeta) => void;
  narration: boolean;
  onNarrationChange: (value: boolean) => void;
  busy?: boolean;
};

const GROUP_ORDER = ["今天", "昨天", "最近七天", "更早"];

export function SessionSidebar({
  book,
  sessions,
  activeId,
  onSelect,
  onNew,
  onDelete,
  narration,
  onNarrationChange,
  busy = false,
}: Props) {
  const [query, setQuery] = useState("");

  const groups = useMemo(() => {
    const visible = sessions
      .filter(
        (session) =>
          (session.answered_count ?? session.message_count) > 0 ||
          Boolean(session.active_turn_id) ||
          session.id === activeId,
      )
      .filter((session) =>
        query.trim()
          ? session.title.toLowerCase().includes(query.trim().toLowerCase())
          : true,
      )
      .sort(
        (a, b) =>
          new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
      );
    const byGroup = new Map<string, SessionMeta[]>();
    for (const session of visible) {
      const label = groupLabel(session.updated_at);
      byGroup.set(label, [...(byGroup.get(label) ?? []), session]);
    }
    return GROUP_ORDER.filter((label) => byGroup.has(label)).map(
      (label) => [label, byGroup.get(label)!] as const,
    );
  }, [sessions, activeId, query]);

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

      <div className="sidebar-setting">
        <label className="setting-row">
          <span>边查边说（旁白）</span>
          <input
            type="checkbox"
            checked={narration}
            onChange={(event) => onNarrationChange(event.target.checked)}
          />
        </label>
        <p className="setting-help">
          {narration
            ? "查证前后会有一句短旁白。"
            : "关闭后更快，工具调用前不再出现短句。"}
        </p>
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
        引用都能回到原文；没有引用的地方会明确标出来。
      </div>
    </>
  );
}

import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import { createSession, deleteSession, getBook, getSession, listSessions } from "../../api";
import type { DonePayload } from "../../types";
import type { ChatMessage, Citation, SessionMeta } from "../../types";
import { formatElapsed, formatRelative } from "../../lib/format";
import { errorText } from "../../lib/errors";
import { ArrowLeftIcon, MenuIcon, CloseIcon, PlusIcon } from "../../ui/icons";
import { Modal } from "../../ui/Modal";
import { CitationDrawer } from "../citations/CitationDrawer";
import { SessionSidebar } from "../sessions/SessionSidebar";
import { Composer } from "./Composer";
import { MessageRow } from "./MessageRow";
import { RichText } from "./RichText";
import { starterPrompts, turnsToMessages } from "./messages";
import { useTurnStream, type TerminalSnapshot } from "./useTurnStream";

const NARRATION_KEY = "bookfriend.narration";

function initialNarration(): boolean {
  try {
    return localStorage.getItem(NARRATION_KEY) !== "off";
  } catch {
    return true;
  }
}

function newId(prefix: string): string {
  return `${prefix}-${Date.now().toString(36)}-${Math.random()
    .toString(36)
    .slice(2, 7)}`;
}

function combine(narration: string, text: string): string {
  return [narration.trim(), text.trim()].filter(Boolean).join("\n\n");
}

function assistantFromDone(payload: DonePayload): ChatMessage {
  return {
    id: newId("a"),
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
    turnId: payload.turn_id,
  };
}

export function BookPage() {
  const { bookId = "", sessionId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const scrollRef = useRef<HTMLDivElement>(null);
  const citationTrigger = useRef<HTMLElement | null>(null);
  const attachedTurnRef = useRef("");
  const creatingRef = useRef(false);
  const sendingRef = useRef(false);

  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [narration, setNarration] = useState(initialNarration);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [citations, setCitations] = useState<Citation[]>([]);
  const [citationsOpen, setCitationsOpen] = useState(false);
  const [deletingId, setDeletingId] = useState("");
  const [pendingDelete, setPendingDelete] = useState<SessionMeta | null>(null);
  const [ask, setAsk] = useState<{
    question: string;
    options?: string[];
  } | null>(null);
  const [stoppedQuestion, setStoppedQuestion] = useState("");
  const [retryQuestion, setRetryQuestion] = useState("");
  const [errorBanner, setErrorBanner] = useState("");

  const bookQuery = useQuery({
    queryKey: ["book", bookId],
    queryFn: () => getBook(bookId),
    enabled: Boolean(bookId),
  });

  const sessionsQuery = useQuery({
    queryKey: ["sessions", bookId],
    queryFn: () => listSessions(bookId),
    enabled: Boolean(bookId),
  });

  const sessionQuery = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () => getSession(sessionId!),
    enabled: Boolean(sessionId) && sessionId !== deletingId,
  });

  const create = useMutation({
    mutationFn: () => createSession(bookId),
    onSuccess: (session) => {
      creatingRef.current = false;
      void queryClient.invalidateQueries({ queryKey: ["sessions", bookId] });
      navigate(`/books/${bookId}/sessions/${session.id}`, { replace: true });
    },
    onError: (error) => {
      creatingRef.current = false;
      setErrorBanner(
        error instanceof Error ? error.message : "新对话创建失败。",
      );
    },
  });

  const startNewSession = create.mutate;

  const deleteOne = useMutation({
    mutationFn: (id: string) => deleteSession(id),
    onMutate: (id) => {
      setDeletingId(id);
    },
    onSuccess: (_result, id) => {
      setPendingDelete(null);
      queryClient.setQueryData<SessionMeta[]>(
        ["sessions", bookId],
        (current) => current?.filter((session) => session.id !== id),
      );
      void queryClient.invalidateQueries({ queryKey: ["sessions", bookId] });
      if (id === sessionId) {
        navigate(`/books/${bookId}`, { replace: true });
      }
    },
    onSettled: () => {
      setDeletingId("");
    },
    onError: (error) => {
      setPendingDelete(null);
      setErrorBanner(
        error instanceof Error ? error.message : "删除会话失败。",
      );
    },
  });

  const deleteOneSession = (session: SessionMeta) => {
    setPendingDelete(session);
  };

  const confirmDelete = () => {
    if (!pendingDelete || deleteOne.isPending) return;
    deleteOne.mutate(pendingDelete.id);
  };

  const refreshSessions = () => {
    void queryClient.invalidateQueries({ queryKey: ["sessions", bookId] });
  };

  const onSettled = (snapshot: TerminalSnapshot) => {
    setDraft("");
    setAsk(null);
    setErrorBanner("");
    if (snapshot.kind === "done" && snapshot.done) {
      const payload = snapshot.done;
      if (payload.ask && !payload.answer) {
        setAsk(payload.ask);
      } else {
        setMessages((current) => [...current, assistantFromDone(payload)]);
        setAsk(payload.ask ?? null);
      }
      setStoppedQuestion("");
      setRetryQuestion("");
    } else if (snapshot.kind === "cancelled") {
      const combined = combine(snapshot.narration, snapshot.text);
      setMessages((current) => [
        ...current,
        {
          id: newId("a"),
          role: "assistant",
          content: combined
            ? `${combined}\n\n（已停止，未完成）`
            : "（已停止）",
          status: "cancelled",
        },
      ]);
      setStoppedQuestion(snapshot.question);
      setRetryQuestion("");
    } else {
      const combined = combine(snapshot.narration, snapshot.text);
      setMessages((current) => [
        ...current,
        {
          id: newId("a"),
          role: "assistant",
          content: combined || "（这次没有答完）",
          status: "error",
          errorDetail: snapshot.error?.detail || snapshot.message || "",
        },
      ]);
      setErrorBanner(
        errorText(
          snapshot.error,
          snapshot.message || "这次请求失败了，可以重试。",
        ),
      );
      setRetryQuestion(snapshot.question);
      setStoppedQuestion("");
    }
    refreshSessions();
    if (sessionId) {
      void queryClient.invalidateQueries({
        queryKey: ["session", sessionId],
      });
    }
  };

  const turn = useTurnStream({ onSettled });
  const attachTurnRef = useRef(turn.attach);
  const detachTurnRef = useRef(turn.detach);

  useEffect(() => {
    attachTurnRef.current = turn.attach;
    detachTurnRef.current = turn.detach;
  }, [turn.attach, turn.detach]);

  useEffect(() => {
    attachedTurnRef.current = "";
    detachTurnRef.current();
  }, [sessionId]);

  useEffect(() => {
    if (sessionId || !sessionsQuery.data) return;
    const sessions = sessionsQuery.data
      .filter((session) => (session.answered_count ?? 0) > 0)
      .sort(
        (a, b) =>
          new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
      );
    const preferred = sessions[0] ?? sessionsQuery.data[0];
    if (preferred) {
      navigate(`/books/${bookId}/sessions/${preferred.id}`, {
        replace: true,
      });
      return;
    }
    if (!creatingRef.current && !errorBanner) {
      creatingRef.current = true;
      startNewSession();
    }
  }, [
    sessionId,
    sessionsQuery.data,
    bookId,
    navigate,
    errorBanner,
    startNewSession,
  ]);

  /* eslint-disable react-hooks/set-state-in-effect --
     Sync a fetched server transcript into the local optimistic transcript. */
  useEffect(() => {
    if (!sessionQuery.data) return;
    const turns = sessionQuery.data.turns ?? [];
    const active = sessionQuery.data.active_turn;
    const base = turnsToMessages(turns);
    if (active) {
      base.push({
        id: `u-active-${active.turn_id}`,
        role: "user",
        content: active.question,
      });
      if (active.status !== "running") {
        const partial = [active.narration, active.text]
          .filter(Boolean)
          .join("\n\n")
          .trim();
        base.push({
          id: `a-active-${active.turn_id}`,
          role: "assistant",
          content: partial || "（这一轮在服务重启时中断）",
          status: "interrupted",
          errorDetail: "上一轮在服务重启时中断",
          process: active.process,
          reasoning: active.reasoning,
          elapsedMs: active.elapsed_ms,
          turnId: active.turn_id,
        });
      }
    }
    setMessages(base);
    const last = turns[turns.length - 1];
    setStoppedQuestion(last?.status === "cancelled" ? last.question : "");
    setRetryQuestion(
      active && active.status !== "running"
        ? active.question
        : last?.status === "error" || last?.status === "interrupted"
          ? last.question
          : "",
    );
    setAsk(sessionQuery.data.pending_ask ?? null);
    setErrorBanner(
      active && active.status !== "running"
        ? "上一轮在服务重启时中断，可以重试。"
        : last?.status === "interrupted"
          ? "上一轮在服务重启时中断，可以重试。"
          : "",
    );
    if (active && active.status === "running") {
      if (
        sessionId &&
        attachedTurnRef.current !== active.turn_id
      ) {
        attachedTurnRef.current = active.turn_id;
        void attachTurnRef.current(sessionId, active.turn_id, active.question, {
          text: active.text,
          narration: active.narration,
          elapsedMs: active.elapsed_ms,
          status: active.status_text,
          startedAt: active.started_at,
          lastEventId: active.last_event_seq,
        });
      }
    } else {
      attachedTurnRef.current = "";
    }
  }, [sessionQuery.data, sessionId]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const scrollToBottom = (smooth = true) => {
    const element = scrollRef.current;
    if (!element) return;
    element.scrollTo({
      top: element.scrollHeight,
      behavior: smooth ? "smooth" : "auto",
    });
  };

  useEffect(() => {
    scrollToBottom(false);
  }, [sessionId]);

  useEffect(() => {
    if (
      turn.state.streaming ||
      messages.length > 0 ||
      turn.state.text ||
      turn.state.narration
    ) {
      scrollToBottom(true);
    }
  }, [
    messages.length,
    turn.state.streaming,
    turn.state.text,
    turn.state.narration,
  ]);

  const changeNarration = (value: boolean) => {
    setNarration(value);
    try {
      localStorage.setItem(NARRATION_KEY, value ? "on" : "off");
    } catch {
      // Private mode can reject storage; the current session still works.
    }
  };

  const run = (text: string, appendUser: boolean) => {
    const clean = text.trim();
    if (!clean || !sessionId || turn.state.streaming || sendingRef.current) {
      return;
    }
    sendingRef.current = true;
    setDraft("");
    setAsk(null);
    setErrorBanner("");
    setStoppedQuestion("");
    setRetryQuestion("");
    if (appendUser) {
      setMessages((current) => [
        ...current,
        { id: newId("u"), role: "user", content: clean },
      ]);
    }
    void turn.start(sessionId, clean, narration).finally(() => {
      sendingRef.current = false;
    });
  };

  const send = () => run(draft, true);

  const selectSession = (session: SessionMeta) => {
    setSidebarOpen(false);
    if (session.id === sessionId) return;
    navigate(`/books/${bookId}/sessions/${session.id}`);
  };

  const newSession = () => {
    setSidebarOpen(false);
    if (create.isPending) return;
    startNewSession();
  };

  const book = bookQuery.data?.book;
  const sessions = sessionsQuery.data ?? [];
  const angles = bookQuery.data?.profile?.angles;
  const prompts = useMemo(() => starterPrompts(angles ?? []), [angles]);
  const activeSession = sessions.find((session) => session.id === sessionId);

  if (bookQuery.isError || sessionsQuery.isError) {
    return (
      <main className="page">
        <p className="library-kicker">打开失败</p>
        <h1 className="library-title">这本书暂时打不开。</h1>
        <p className="library-lede">
          {bookQuery.error instanceof Error
            ? bookQuery.error.message
            : sessionsQuery.error instanceof Error
              ? sessionsQuery.error.message
              : "刷新一下再试。"}
        </p>
        <a className="primary-button" href="/" style={{ marginTop: 24 }}>
          回书房
        </a>
      </main>
    );
  }

  if (!book) {
    return (
      <main className="page">
        <p className="library-kicker">书房</p>
        <h1 className="library-title">正在打开这本书…</h1>
      </main>
    );
  }

  const sidebar = (
    <SessionSidebar
      book={book}
      sessions={sessions}
      activeId={sessionId}
      onSelect={selectSession}
      onNew={newSession}
      onDelete={deleteOneSession}
      narration={narration}
      onNarrationChange={changeNarration}
      busy={create.isPending}
    />
  );

  return (
    <div className="book-page">
      <header className="book-topbar">
        <button
          className="icon-button"
          onClick={() => navigate("/")}
          aria-label="回书房"
        >
          <ArrowLeftIcon />
        </button>
        <button
          className="icon-button mobile-only"
          onClick={() => setSidebarOpen(true)}
          aria-label="打开会话"
        >
          <MenuIcon />
        </button>
        <div className="book-heading">
          <span className="book-title">{book.title}</span>
          <span className="book-byline">
            {book.author || "作者未填"} · {book.chapter_count} 节
          </span>
        </div>
        {activeSession && (
          <span className="topbar-subtitle desktop-only">
            {formatRelative(activeSession.updated_at)}
          </span>
        )}
        <button
          className="ghost-button mobile-new"
          onClick={newSession}
          disabled={create.isPending}
        >
          <PlusIcon width={14} height={14} />
          新对话
        </button>
      </header>

      <div className="book-body">
        <aside className="sidebar desktop-sidebar" aria-label="会话">
          {sidebar}
        </aside>

        <Dialog.Root open={sidebarOpen} onOpenChange={setSidebarOpen}>
          <Dialog.Portal>
            <Dialog.Overlay className="dialog-overlay" />
            <Dialog.Content className="dialog-content sidebar-drawer">
              <Dialog.Title className="sr-only">会话</Dialog.Title>
              <Dialog.Close
                className="icon-button dialog-close"
                aria-label="关闭会话"
              >
                <CloseIcon />
              </Dialog.Close>
              {sidebar}
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>

        <main className="chat-pane">
          <div className="chat-scroll" ref={scrollRef}>
            <div className="chat-inner">
              {messages.length === 0 &&
              !turn.state.streaming &&
              !turn.state.text &&
              !turn.state.narration ? (
                <section className="empty-chat">
                  <div>
                    <p className="library-kicker">开始聊</p>
                    <h1 className="empty-chat-title">
                      书已经读完了。你想先聊谁？
                    </h1>
                    <p className="empty-chat-copy">
                      可以直接问一个人、一段情节，或者一个你拿不准的地方。
                      它会先查原文，再给判断。
                    </p>
                  </div>
                  <div className="starter-list">
                    {prompts.map((prompt) => (
                      <button
                        key={prompt}
                        className="starter-chip"
                        onClick={() => {
                          setDraft(prompt);
                          window.requestAnimationFrame(() =>
                            document
                              .querySelector<HTMLTextAreaElement>(
                                ".composer textarea",
                              )
                              ?.focus(),
                          );
                        }}
                      >
                        {prompt}
                      </button>
                    ))}
                  </div>
                  {errorBanner && (
                    <div className="error-banner">
                      <span>{errorBanner}</span>
                      <button className="ghost-button" onClick={newSession}>
                        重试
                      </button>
                    </div>
                  )}
                </section>
              ) : (
                <div className="message-list">
                  {messages.map((message) => (
                    <MessageRow
                      key={message.id}
                      message={message}
                      onCitations={(items) => {
                        citationTrigger.current =
                          document.activeElement as HTMLElement | null;
                        setCitations(items);
                        setCitationsOpen(true);
                      }}
                    />
                  ))}

                  {turn.state.streaming && (
                    <article className="message-assistant">
                      <div className="assistant-mark" aria-hidden="true">
                        书
                      </div>
                      <div className="assistant-content">
                        {turn.state.narration && (
                          <div className="narration">
                            <RichText text={turn.state.narration} />
                          </div>
                        )}
                        {turn.state.text && <RichText text={turn.state.text} />}
                        <div className="status-line" aria-live="polite">
                          <span className="status-dot" />
                          {turn.state.status || "在翻书"}
                          {formatElapsed(turn.state.elapsed) ? (
                            <span className="status-elapsed">
                              · {formatElapsed(turn.state.elapsed)}
                            </span>
                          ) : null}
                        </div>
                      </div>
                    </article>
                  )}

                  {ask && !turn.state.streaming && (
                    <div className="ask-card">
                      <p className="ask-label">想先确认一下</p>
                      <p className="ask-question">{ask.question}</p>
                      {ask.options && ask.options.length > 0 && (
                        <div className="ask-options">
                          {ask.options.map((option) => (
                            <button
                              key={option}
                              className="ghost-button"
                              onClick={() => run(option, true)}
                            >
                              {option}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {stoppedQuestion && !turn.state.streaming && (
                    <div className="stopped-banner">
                      <span>这轮停在这里，要继续吗？</span>
                      <button
                        className="ghost-button"
                        onClick={() => run(stoppedQuestion, false)}
                      >
                        继续
                      </button>
                    </div>
                  )}

                  {errorBanner && !turn.state.streaming && (
                    <div className="error-banner">
                      <span>{errorBanner}</span>
                      {retryQuestion && (
                        <button
                          className="ghost-button"
                          onClick={() => run(retryQuestion, false)}
                        >
                          重试
                        </button>
                      )}
                    </div>
                  )}
                </div>
              )}
            </div>
          </div>

          <Composer
            value={draft}
            onChange={setDraft}
            onSend={send}
            onStop={() => void turn.stop()}
            streaming={turn.state.streaming}
            cancelling={turn.state.cancelling}
            disabled={!sessionId}
          />
        </main>
      </div>

      <Modal
        open={Boolean(pendingDelete)}
        onOpenChange={(open) => {
          if (!open && !deleteOne.isPending) setPendingDelete(null);
        }}
        title="删除这段对话？"
        description={
          pendingDelete ? `“${pendingDelete.title || "新对话"}”` : undefined
        }
      >
        <p className="delete-copy">
          删除后不可恢复。对话记录和引用会一起清掉，书本身不受影响。
        </p>
        <div className="form-actions">
          <button
            className="ghost-button"
            onClick={() => setPendingDelete(null)}
            disabled={deleteOne.isPending}
            autoFocus
          >
            取消
          </button>
          <button
            className="primary-button"
            onClick={confirmDelete}
            disabled={deleteOne.isPending}
          >
            {deleteOne.isPending ? "正在删除…" : "删除"}
          </button>
        </div>
      </Modal>

      <CitationDrawer
        bookId={bookId}
        citations={citations}
        open={citationsOpen}
        onOpenChange={setCitationsOpen}
        onRestoreFocus={() => citationTrigger.current?.focus()}
      />
    </div>
  );
}

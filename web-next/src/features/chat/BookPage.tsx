import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams } from "react-router-dom";
import {
  createSession,
  deleteSession,
  getBook,
  getSessionProjections,
  listHarnessSessions,
} from "../../api";
import type { Citation, HarnessSessionRow } from "../../types";
import { formatElapsed, formatRelative } from "../../lib/format";
import { ArrowLeftIcon, MenuIcon, CloseIcon, PlusIcon } from "../../ui/icons";
import { Modal } from "../../ui/Modal";
import { CitationDrawer } from "../citations/CitationDrawer";
import { SessionSidebar } from "../sessions/SessionSidebar";
import { Composer } from "./Composer";
import { MessageRow } from "./MessageRow";
import { RichText } from "./RichText";
import { starterPrompts } from "./messages";
import { useSessionRuntime } from "../../runtime/useSessionRuntime";

export function BookPage() {
  const { bookId = "", sessionId } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const scrollRef = useRef<HTMLDivElement>(null);
  const citationTrigger = useRef<HTMLElement | null>(null);
  const attachedTurnRef = useRef("");
  const creatingRef = useRef(false);
  const sendingRef = useRef(false);

  const [draft, setDraft] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [citations, setCitations] = useState<Citation[]>([]);
  const [citationsOpen, setCitationsOpen] = useState(false);
  const [deletingId, setDeletingId] = useState("");
  const [pendingDelete, setPendingDelete] =
    useState<HarnessSessionRow | null>(null);
  const [pageError, setPageError] = useState("");

  const bookQuery = useQuery({
    queryKey: ["book", bookId],
    queryFn: () => getBook(bookId),
    enabled: Boolean(bookId),
  });

  const sessionsQuery = useQuery({
    queryKey: ["sessions", bookId],
    queryFn: () => listHarnessSessions(bookId),
    enabled: Boolean(bookId),
  });

  const sessionQuery = useQuery({
    queryKey: ["session", sessionId],
    queryFn: () => getSessionProjections(sessionId!),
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
      setPageError(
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
      queryClient.setQueryData<HarnessSessionRow[]>(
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
      setPageError(
        error instanceof Error ? error.message : "删除会话失败。",
      );
    },
  });

  const deleteOneSession = (session: HarnessSessionRow) => {
    setPendingDelete(session);
  };

  const confirmDelete = () => {
    if (!pendingDelete || deleteOne.isPending) return;
    deleteOne.mutate(pendingDelete.id);
  };

  const refreshSessions = () => {
    void queryClient.invalidateQueries({ queryKey: ["sessions", bookId] });
  };

  const onSettled = () => {
    setDraft("");
    refreshSessions();
    if (sessionId) {
      void queryClient.invalidateQueries({
        queryKey: ["session", sessionId],
      });
    }
  };

  const runtime = useSessionRuntime({ onSettled });
  const hydrateSession = runtime.hydrate;
  const attachTurnRef = useRef(runtime.attach);
  const detachTurnRef = useRef(runtime.detach);

  useEffect(() => {
    attachTurnRef.current = runtime.attach;
    detachTurnRef.current = runtime.detach;
  }, [runtime.attach, runtime.detach]);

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
    if (!creatingRef.current && !pageError) {
      creatingRef.current = true;
      startNewSession();
    }
  }, [
    sessionId,
    sessionsQuery.data,
    bookId,
    navigate,
    pageError,
    startNewSession,
  ]);

  useEffect(() => {
    if (!sessionQuery.data) return;
    hydrateSession(sessionQuery.data);
    const active = sessionQuery.data.projections.activeTurn;
    if (
      active &&
      active.status === "running" &&
      sessionId &&
      attachedTurnRef.current !== active.turn_id
    ) {
      attachedTurnRef.current = active.turn_id;
      void attachTurnRef.current(sessionId, active.turn_id, active.question, {
        text: active.text,
        elapsedMs: active.elapsed_ms,
        status: active.status_text,
        startedAt: active.started_at,
        lastEventId: active.last_event_seq,
      });
    } else if (!active || active.status !== "running") {
      attachedTurnRef.current = "";
    }
  }, [sessionQuery.data, sessionId, hydrateSession]);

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

  const activeText = runtime.state.active?.text ?? "";
  const transcript = runtime.state.transcript;

  useEffect(() => {
    if (runtime.streaming || transcript.length > 0 || activeText) {
      scrollToBottom(true);
    }
  }, [transcript.length, runtime.streaming, activeText]);

  const run = (text: string) => {
    const clean = text.trim();
    if (!clean || !sessionId || runtime.streaming || sendingRef.current) {
      return;
    }
    sendingRef.current = true;
    setDraft("");
    setPageError("");
    void runtime.start(sessionId, clean).finally(() => {
      sendingRef.current = false;
    });
  };

  const send = () => run(draft);

  const selectSession = (session: HarnessSessionRow) => {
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
  const banner = pageError || runtime.state.errorBanner;
  const ask = runtime.state.pendingAsk;
  const stoppedQuestion = runtime.state.stoppedQuestion;
  const retryQuestion = runtime.state.retryQuestion;
  const active = runtime.state.active;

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
              {transcript.length === 0 &&
              !runtime.streaming &&
              !activeText ? (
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
                  {banner && (
                    <div className="error-banner">
                      <span>{banner}</span>
                      <button className="ghost-button" onClick={newSession}>
                        重试
                      </button>
                    </div>
                  )}
                </section>
              ) : (
                <div className="message-list">
                  {transcript.map((message) => (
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

                  {active && (
                    <MessageRow
                      key={`u-${active.turnId}`}
                      message={{
                        id: `u-${active.turnId}`,
                        role: "user",
                        content: active.question,
                      }}
                      onCitations={() => undefined}
                    />
                  )}

                  {runtime.streaming && active && (
                    <article className="message-assistant">
                      <div className="assistant-mark" aria-hidden="true">
                        书
                      </div>
                      <div className="assistant-content">
                        {active.text && <RichText text={active.text} />}
                        <div className="status-line" aria-live="polite">
                          <span className="status-dot" />
                          {active.statusText || "在翻书"}
                          {formatElapsed(active.elapsedMs) ? (
                            <span className="status-elapsed">
                              · {formatElapsed(active.elapsedMs)}
                            </span>
                          ) : null}
                        </div>
                      </div>
                    </article>
                  )}

                  {ask && !runtime.streaming && (
                    <div className="ask-card">
                      <p className="ask-label">想先确认一下</p>
                      <p className="ask-question">{ask.question}</p>
                      {ask.options && ask.options.length > 0 && (
                        <div className="ask-options">
                          {ask.options.map((option) => (
                            <button
                              key={option}
                              className="ghost-button"
                              onClick={() => run(option)}
                            >
                              {option}
                            </button>
                          ))}
                        </div>
                      )}
                    </div>
                  )}

                  {stoppedQuestion && !runtime.streaming && (
                    <div className="stopped-banner">
                      <span>这轮停在这里，要继续吗？</span>
                      <button
                        className="ghost-button"
                        onClick={() => run(stoppedQuestion)}
                      >
                        继续
                      </button>
                    </div>
                  )}

                  {banner && !runtime.streaming && (
                    <div className="error-banner">
                      <span>{banner}</span>
                      {retryQuestion && (
                        <button
                          className="ghost-button"
                          onClick={() => run(retryQuestion)}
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
            onStop={() => void runtime.stop()}
            streaming={runtime.streaming}
            cancelling={runtime.state.cancelling}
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

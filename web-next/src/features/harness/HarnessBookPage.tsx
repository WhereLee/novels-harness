import * as Dialog from "@radix-ui/react-dialog";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router-dom";
import { getBook } from "../../api";
import type { BookRecord, ChatMessage, Citation, SessionSummary } from "../../types";
import {
  activeTurn,
  assistantDraft,
  pendingAsk,
  reasoningOfMessage,
  textOfMessage,
  transcriptEntries,
} from "../../harness/views";
import {
  createHarnessSession,
  deleteHarnessSession,
  listHarnessSessions,
  toSessionSummary,
  type HarnessSessionRow,
} from "../../harness/sessionsApi";
import { useSessionRuntime } from "../../harness/useSessionRuntime";
import { CitationDrawer } from "../citations/CitationDrawer";
import { SessionSidebar } from "../sessions/SessionSidebar";
import { Composer } from "../chat/Composer";
import { MessageRow } from "../chat/MessageRow";
import { ReasoningNote } from "../chat/ReasoningNote";
import { RichText } from "../chat/RichText";
import { stepsByTurn } from "../chat/progress";
import { TurnProgress } from "../chat/TurnProgress";
import { ModelPicker } from "../models/ModelPicker";
import { Modal } from "../../ui/Modal";
import { CloseIcon, MenuIcon, PlusIcon } from "../../ui/icons";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : "请求失败了。";
}

function rowsToMessages(rows: HarnessSessionRow[], book: BookRecord): SessionSummary[] {
  return rows.map((row) => toSessionSummary(book, row));
}

export function HarnessBookPage() {
  const { bookId = "", sessionId } = useParams();
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const creatingRef = useRef(false);
  const [errorBanner, setErrorBanner] = useState("");

  const bookQuery = useQuery({
    queryKey: ["book", bookId],
    queryFn: ({ signal }) => getBook(bookId, signal),
    enabled: Boolean(bookId),
  });
  const sessionsQuery = useQuery({
    queryKey: ["harness-sessions", bookId],
    queryFn: () => listHarnessSessions(bookId),
    enabled: Boolean(bookId),
  });

  const create = useMutation({
    mutationFn: () => createHarnessSession(bookId),
    onSuccess: (row) => {
      creatingRef.current = false;
      void queryClient.invalidateQueries({ queryKey: ["harness-sessions", bookId] });
      navigate(`/books/${bookId}/sessions/${row.id}`, { replace: true });
    },
    onError: (error) => {
      creatingRef.current = false;
      setErrorBanner(errorText(error));
    },
  });

  const book = bookQuery.data?.book;
  const rows = useMemo(() => sessionsQuery.data ?? [], [sessionsQuery.data]);
  const sessions = book ? rowsToMessages(rows, book) : [];
  const [pendingDelete, setPendingDelete] = useState<SessionSummary | null>(
    null,
  );

  const remove = useMutation({
    mutationFn: (session: SessionSummary) => deleteHarnessSession(session.id),
    onSuccess: (_data, session) => {
      setPendingDelete(null);
      void queryClient.invalidateQueries({
        queryKey: ["harness-sessions", bookId],
      });
      if (session.id === sessionId) {
        const remaining = rows.filter((row) => row.id !== session.id);
        navigate(
          remaining[0]
            ? `/books/${bookId}/sessions/${remaining[0].id}`
            : `/books/${bookId}`,
          { replace: true },
        );
      }
    },
    onError: (error) => {
      setPendingDelete(null);
      setErrorBanner(errorText(error));
    },
  });

  const refreshSessions = useCallback(() => {
    void queryClient.invalidateQueries({
      queryKey: ["harness-sessions", bookId],
    });
  }, [queryClient, bookId]);

  const createSession = create.mutate;
  const preferredSession = searchParams.get("session");
  const sessionsLoading = sessionsQuery.isLoading;
  useEffect(() => {
    if (!book || sessionId || creatingRef.current) return;
    if (sessionsLoading) return;
    const target =
      (preferredSession && rows.some((row) => row.id === preferredSession)
        ? preferredSession
        : rows[0]?.id) ?? "";
    if (target) {
      navigate(`/books/${bookId}/sessions/${target}`, { replace: true });
      return;
    }
    creatingRef.current = true;
    createSession();
  }, [
    book,
    sessionId,
    sessionsLoading,
    preferredSession,
    rows,
    bookId,
    navigate,
    createSession,
  ]);

  if (bookQuery.isError || sessionsQuery.isError) {
    return (
      <main className="page">
        <p className="library-kicker">打开失败</p>
        <h1 className="library-title">这本书暂时打不开。</h1>
        <p className="library-lede">{errorBanner || "回到书架再试一次。"}</p>
        <a className="primary-button" href="/" style={{ marginTop: 24 }}>
          回书房
        </a>
      </main>
    );
  }

  if (!book || !sessionId) {
    return (
      <main className="page">
        <p className="library-kicker">书房</p>
        <h1 className="library-title">正在打开会话…</h1>
        {errorBanner && <p className="library-lede">{errorBanner}</p>}
      </main>
    );
  }

  return (
    <>
      <HarnessBookShell
        book={book}
        sessionId={sessionId}
        sessions={sessions}
        rows={rows}
        onNew={() => create.mutate()}
        onSelect={(session) =>
          navigate(`/books/${bookId}/sessions/${session.id}`)
        }
        onDelete={(session) => setPendingDelete(session)}
        onSessionsChanged={refreshSessions}
        onBookStatus={(status) => setErrorBanner(status)}
      />
      <Modal
        open={Boolean(pendingDelete)}
        onOpenChange={(open) => {
          if (!open && !remove.isPending) setPendingDelete(null);
        }}
        title="删除这段对话？"
        description={
          pendingDelete
            ? `「${pendingDelete.title || "新对话"}」删除后不能恢复。`
            : undefined
        }
      >
        <div className="form-actions">
          <button
            className="ghost-button"
            onClick={() => setPendingDelete(null)}
            disabled={remove.isPending}
          >
            取消
          </button>
          <button
            className="primary-button"
            onClick={() => pendingDelete && remove.mutate(pendingDelete)}
            disabled={remove.isPending}
          >
            {remove.isPending ? "正在删除…" : "删除"}
          </button>
        </div>
      </Modal>
    </>
  );
}

type ShellProps = {
  book: BookRecord;
  sessionId: string;
  sessions: SessionSummary[];
  rows: HarnessSessionRow[];
  onNew: () => void;
  onSelect: (session: SessionSummary) => void;
  onDelete: (session: SessionSummary) => void;
  onSessionsChanged: () => void;
  onBookStatus: (status: string) => void;
};

function HarnessBookShell({
  book,
  sessionId,
  sessions,
  rows,
  onNew,
  onSelect,
  onDelete,
  onSessionsChanged,
  onBookStatus,
}: ShellProps) {
  const navigate = useNavigate();
  const { state, submit, cancelTurn } = useSessionRuntime(sessionId);
  const [draft, setDraft] = useState("");
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [citations, setCitations] = useState<Citation[]>([]);
  const [citationsOpen, setCitationsOpen] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [stopError, setStopError] = useState("");
  const citationTrigger = useRef<HTMLElement | null>(null);
  const scrollRef = useRef<HTMLDivElement>(null);
  const stickRef = useRef(true);

  const row = rows.find((item) => item.id === sessionId);
  const messages = useMemo(() => readerMessages(state), [state]);
  const turn = activeTurn(state);
  const running = turn !== null;
  const draftTurn = assistantDraft(state);
  const ask = pendingAsk(state);
  const failed = state.status === "error" || state.pending.some((p) => p.state === "failed");
  const liveSteps = useMemo(
    () =>
      turn ? stepsByTurn(transcriptEntries(state)).get(turn.turn) ?? [] : [],
    [state, turn],
  );

  const scrollToBottom = useCallback(() => {
    const node = scrollRef.current;
    if (node) node.scrollTop = node.scrollHeight;
  }, []);

  // Follow the stream only while the reader stays at the bottom; once they
  // scroll up to read, new deltas must not yank the page down again.
  useEffect(() => {
    stickRef.current = true;
    scrollToBottom();
  }, [sessionId, scrollToBottom]);

  useEffect(() => {
    if (stickRef.current) scrollToBottom();
  }, [messages.length, draftTurn?.text, turn?.reasoning, scrollToBottom]);

  useEffect(() => {
    scrollToBottom();
  }, [ask?.question, scrollToBottom]);

  const followScroll = () => {
    const node = scrollRef.current;
    if (!node) return;
    const distance = node.scrollHeight - node.scrollTop - node.clientHeight;
    stickRef.current = distance < 64;
  };

  const wasRunning = useRef(false);
  useEffect(() => {
    if (wasRunning.current && !running) onSessionsChanged();
    wasRunning.current = running;
  }, [running, onSessionsChanged]);

  useEffect(() => {
    onBookStatus(
      stopError || (failed ? "连接或请求出错了，可以重试。" : ""),
    );
  }, [failed, stopError, onBookStatus]);

  const send = () => {
    const text = draft.trim();
    if (!text || running) return;
    setDraft("");
    stickRef.current = true;
    void submit(text);
  };

  const stop = () => {
    if (cancelling) return;
    setCancelling(true);
    setStopError("");
    void cancelTurn()
      .then((error) => {
        if (error) setStopError(`停止请求失败了：${error}`);
      })
      .finally(() => setCancelling(false));
  };

  const openCitations = (source: Citation[]) => {
    const trigger = document.activeElement;
    if (trigger instanceof HTMLElement) citationTrigger.current = trigger;
    setCitations(source);
    setCitationsOpen(true);
  };

  const sidebar = (
    <SessionSidebar
      book={book}
      sessions={sessions}
      activeId={sessionId}
      onSelect={(session) => {
        onSelect(session);
        setSidebarOpen(false);
      }}
      onNew={() => {
        onNew();
        setSidebarOpen(false);
      }}
      onDelete={onDelete}
      busy={running}
    />
  );

  return (
    <div className="book-page">
      <header className="book-topbar">
        <button
          className="icon-button"
          aria-label="回书房"
          onClick={() => navigate("/")}
        >
          ←
        </button>
        <button
          className="icon-button mobile-only"
          aria-label="会话列表"
          onClick={() => setSidebarOpen(true)}
        >
          <MenuIcon />
        </button>
        <div className="book-heading">
          <span className="book-title">{book.title}</span>
          <span className="book-byline">
            {row?.title || "新对话"} · {running ? "正在回答" : "就绪"}
          </span>
        </div>
        <ModelPicker disabled={running} />
        <button className="ghost-button mobile-new" onClick={onNew}>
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
              <Dialog.Close asChild>
                <button className="icon-button dialog-close" aria-label="关闭">
                  <CloseIcon />
                </button>
              </Dialog.Close>
              {sidebar}
            </Dialog.Content>
          </Dialog.Portal>
        </Dialog.Root>

        <main className="chat-pane">
          <div className="chat-scroll" ref={scrollRef} onScroll={followScroll}>
            <div className="chat-inner">
              {messages.length === 0 && !running && !ask && (
                <section className="empty-chat">
                  <p className="library-kicker">开始聊</p>
                  <h1 className="empty-chat-title">从原文里找答案。</h1>
                  <p className="empty-chat-copy">
                    问人物、情节、章号，或者你拿不准的一个细节。
                  </p>
                </section>
              )}
              <div className="message-list">
                {messages.map((message, index) => (
                  <MessageRow
                    key={`${message.id}-${index}`}
                    message={message}
                    onCitations={openCitations}
                  />
                ))}
                {turn && (
                  <article className="message-assistant">
                    <div className="assistant-mark" aria-hidden="true">
                      书
                    </div>
                    <div className="assistant-content">
                      <TurnProgress
                        steps={liveSteps}
                        startedAt={turn.started_at}
                        writing={Boolean(draftTurn?.text)}
                      />
                      {!draftTurn?.text && turn.reasoning?.trim() ? (
                        <ReasoningNote text={turn.reasoning} live />
                      ) : null}
                      {draftTurn?.text ? (
                        <RichText text={draftTurn.text} />
                      ) : null}
                    </div>
                  </article>
                )}
                {ask && (
                  <div className="ask-card">
                    <p className="ask-label">想先确认一下</p>
                    <p className="ask-question">{ask.question}</p>
                    {Array.isArray(ask.options) && ask.options.length > 0 && (
                      <div className="ask-options">
                        {ask.options.map((option) => (
                          <button
                            key={option}
                            className="ghost-button"
                            onClick={() => {
                              setDraft(option);
                              stickRef.current = true;
                              void submit(option);
                            }}
                          >
                            {option}
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                )}
                {failed && (
                  <div className="error-banner">
                    这次没有顺利完成，可以再问一次。
                  </div>
                )}
              </div>
            </div>
          </div>
          <Composer
            value={draft}
            onChange={setDraft}
            onSend={send}
            onStop={stop}
            streaming={running}
            cancelling={cancelling}
            disabled={state.status === "ended"}
          />
        </main>
      </div>

      <CitationDrawer
        bookId={book.id}
        citations={citations}
        open={citationsOpen}
        onOpenChange={setCitationsOpen}
        onRestoreFocus={() => citationTrigger.current?.focus()}
      />
    </div>
  );
}

function readerMessages(state: ReturnType<typeof useSessionRuntime>["state"]): ChatMessage[] {
  const latest = state.rows.latestTurn?.value as
    | {
        status?: string;
        interrupted?: boolean;
        turn?: number;
        started_at?: number;
        ended_at?: number;
      }
    | undefined;
  const entries = transcriptEntries(state);
  const lastAssistantSeq = [...entries]
    .reverse()
    .find((entry) => entry.type === "assistant/message")?.seq;
  const turnsWithText = new Set<number>();
  const assistantTurns = new Set<number>();
  for (const entry of entries) {
    if (entry.type !== "assistant/message" || !entry.message) continue;
    const turn = (entry as { turn?: number }).turn;
    if (typeof turn === "number") assistantTurns.add(turn);
    if (
      typeof turn === "number" &&
      textOfMessage(entry.message as never).trim()
    ) {
      turnsWithText.add(turn);
    }
  }
  const emptyTerminalTurns = new Set<number>();
  const lastAssistantByTurn = new Map<number, number>();
  const out: ChatMessage[] = [];
  for (const entry of entries) {
    if (entry.type !== "user/message" && entry.type !== "assistant/message") {
      continue;
    }
    const message = entry.message;
    if (!message) continue;
    const role = message.role === "assistant" ? "assistant" : "user";
    const text = textOfMessage(message as never).trim();
    const reasoning =
      role === "assistant"
        ? reasoningOfMessage(message as never).trim() || undefined
        : undefined;
    const citations = (message as { citations?: Citation[] }).citations ?? [];
    const observed = (message as { observedSpans?: number }).observedSpans;
    const turnStatus = (entry as { turnStatus?: string }).turnStatus;
    const entryTurn = (entry as { turn?: number }).turn;
    const isLatestAssistant =
      role === "assistant" && entry.seq === lastAssistantSeq;
    const status =
      role !== "assistant"
        ? "completed"
        : turnStatus ??
          (isLatestAssistant && latest?.interrupted
            ? "interrupted"
            : isLatestAssistant && latest?.status
              ? latest.status
              : "completed");
    // A turn stopped before any text exists (tool-call phase) still needs a
    // visible stopped/failed note; tool-only messages mid-turn stay hidden.
    const terminal =
      status === "cancelled" ||
      status === "interrupted" ||
      status === "failed" ||
      status === "error" ||
      status === "aborted";
    if (!text && !terminal) continue;
    if (!text) {
      // One stop/failure note per turn: a turn can append several tool-phase
      // assistant entries, and a turn with text already shows its own note.
      if (typeof entryTurn === "number") {
        if (turnsWithText.has(entryTurn) || emptyTerminalTurns.has(entryTurn)) continue;
        emptyTerminalTurns.add(entryTurn);
      }
    }
    out.push({
      id: String(entry.seq),
      role,
      content: text,
      citations,
      observedSpans: observed ?? citations.length,
      status,
      reasoning,
    });
    if (role === "assistant" && typeof entryTurn === "number") {
      lastAssistantByTurn.set(entryTurn, out.length - 1);
    }
  }
  const progressByTurn = stepsByTurn(entries);
  const durationFor = (turnNumber: number): number | undefined => {
    if (
      latest?.turn !== turnNumber ||
      typeof latest.started_at !== "number" ||
      typeof latest.ended_at !== "number"
    ) {
      return undefined;
    }
    return Math.max(0, latest.ended_at - latest.started_at);
  };
  // A turn stopped before its first assistant entry has nothing to attach the
  // note to; surface the terminal state so the reader still sees the stop.
  const latestTurn = latest as { turn?: number; status?: string } | undefined;
  const latestStatus = latest?.interrupted
    ? "interrupted"
    : String(latestTurn?.status ?? "");
  const turnTerminal = new Set(["cancelled", "interrupted", "aborted", "failed", "error"]);
  if (
    typeof latestTurn?.turn === "number" &&
    turnTerminal.has(latestStatus) &&
    !assistantTurns.has(latestTurn.turn) &&
    entries.some((entry) => entry.type === "user/message")
  ) {
    out.push({
      id: `stopped-${latestTurn.turn}`,
      role: "assistant",
      content: "",
      citations: [],
      observedSpans: 0,
      status: latestStatus,
      process: progressByTurn.get(latestTurn.turn),
      elapsedMs: durationFor(latestTurn.turn),
    });
  }
  for (const [turnNumber, steps] of progressByTurn) {
    if (steps.length === 0) continue;
    const index = lastAssistantByTurn.get(turnNumber);
    if (index === undefined) continue;
    out[index] = {
      ...out[index],
      process: steps,
      elapsedMs: durationFor(turnNumber),
    };
  }
  return out;
}

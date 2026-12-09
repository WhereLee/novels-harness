import {
  lazy,
  memo,
  Suspense,
  useCallback,
  useEffect,
  useRef,
  useState,
} from "react";
import {
  cancelSession,
  compactSession,
  createSession,
  getSession,
  getSessionContext,
  listSessions,
  readChapter,
  resumeTurnStream,
  streamMessage,
} from "../api";
import type { StreamEvent } from "../api";
import type {
  Ask,
  BookDetail,
  ChatMessage,
  Citation,
  ContextInfo,
  ErrorPayload,
  ProcessStep,
  SessionMeta,
} from "../types";

const KnowledgePanel = lazy(() => import("./KnowledgePanel"));

type Props = {
  detail: BookDetail;
  labMode: boolean;
  onBack: () => void;
};

function newId(prefix: string): string {
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2, 8)}`;
}

function uniqueCitations(citations: Citation[] | undefined): Citation[] {
  if (!citations?.length) return [];
  const byLine = new Map<string, Citation>();
  for (const citation of citations) {
    const key = [
      citation.chapter,
      citation.line,
      citation.end ?? citation.line,
      citation.quote_hash ?? citation.text.slice(0, 24),
    ].join(":");
    const current = byLine.get(key);
    if (!current || (citation.kind === "quoted" && current.kind !== "quoted")) {
      byLine.set(key, citation);
    }
  }
  return [...byLine.values()];
}

function readerCitations(citations: Citation[]): Citation[] {
  return citations
    .filter((citation) => citation.kind === "quoted")
    .slice(0, 3);
}

function normalizeCitationText(text: string): string {
  return text
    .replace(/^\s*\d+\t/gm, "")
    .replace(/\s+/g, "")
    .replace(/[“”‘’"'「」『』…]/g, "");
}

function errorMessage(payload: ErrorPayload): string {
  switch (payload.kind) {
    case "deadline":
      return "这轮时间预算用完了。可以重试，或者把问题收窄一点。";
    case "rate_limit":
      return "模型服务现在有点忙，稍等一会儿再试。";
    case "timeout":
      return "这次等太久了，可以重试。";
    case "network":
      return "连接断了，可以重试。";
    case "unavailable":
      return "模型服务暂时不可用，可以重试。";
    case "content_filter":
      return "这次内容被模型过滤了，换个问法试试。";
    case "tool_error":
      return "查原文时出错了，可以重试。";
    default:
      return payload.message || "这次请求失败了。";
  }
}

function formatTokens(value?: number): string {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  if (value >= 100_000) return `${Math.round(value / 1000)}K`;
  if (value >= 10_000) return `${(value / 1000).toFixed(1)}K`;
  return value.toLocaleString("zh-CN");
}

function confidenceLabel(value?: string): string {
  if (value === "high") return "清晰";
  if (value === "medium") return "成形";
  if (value === "low") return "初步";
  return "通用";
}

function starterPrompts(detail: BookDetail): string[] {
  const angles = detail.profile?.angles ?? [];
  const prompts = angles.slice(0, 3).map((angle) => `聊聊：${angle}`);
  if (prompts.length) return prompts;
  return [
    "这本书里，你最想先聊谁？",
    "哪一段你最先想聊？",
    "这本书最打动你的是什么？",
  ];
}

function RichText({ text }: { text: string }) {
  const paragraphs = text.split(/\n{2,}/);
  return (
    <>
      {paragraphs.map((paragraph, index) => {
        const lines = paragraph.split("\n");
        if (lines.every((line) => line.startsWith(">"))) {
          return (
            <blockquote key={index}>
              {lines.map((line) => line.replace(/^>\s?/, "")).join("\n")}
            </blockquote>
          );
        }
        return (
          <p key={index}>
            {lines.map((line, lineIndex) => (
              <span key={lineIndex}>
                {lineIndex > 0 && <br />}
                {line.split(/(\*\*[^*]+\*\*)/g).map((part, partIndex) => {
                  if (part.startsWith("**") && part.endsWith("**")) {
                    return <strong key={partIndex}>{part.slice(2, -2)}</strong>;
                  }
                  return <span key={partIndex}>{part}</span>;
                })}
              </span>
            ))}
          </p>
        );
      })}
    </>
  );
}

function processSummary(
  steps: ProcessStep[],
  running: boolean,
  elapsedMs?: number,
): string {
  if (running) {
    const current = [...steps].reverse().find((step) => step.status === "running");
    const seconds =
      elapsedMs && elapsedMs > 0
        ? `${Math.round(elapsedMs / 1000)}s`
        : "";
    return [current?.label || "在翻书", seconds].filter(Boolean).join(" · ");
  }
  const seconds =
    elapsedMs && elapsedMs > 0 ? `${(elapsedMs / 1000).toFixed(1)}s` : "";
  return [`${steps.length} 步`, seconds].filter(Boolean).join(" · ");
}

function ProcessPanel({
  steps,
  reasoning,
  running,
  forceOpen = false,
  compact = false,
  elapsedMs,
}: {
  steps: ProcessStep[];
  reasoning?: string;
  running: boolean;
  forceOpen?: boolean;
  compact?: boolean;
  elapsedMs?: number;
}) {
  const [open, setOpen] = useState(running || forceOpen);
  const [now, setNow] = useState(Date.now());
  const startedRef = useRef(Date.now());

  useEffect(() => {
    if (forceOpen) {
      setOpen(true);
    } else if (running) {
      setOpen(true);
    } else {
      setOpen(false);
    }
  }, [running, forceOpen]);

  useEffect(() => {
    if (!running) return;
    startedRef.current = Date.now();
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [running]);

  const liveElapsed = running
    ? Math.max(elapsedMs || 0, now - startedRef.current)
    : elapsedMs;

  if (!steps.length && !reasoning?.trim()) return null;

  if (compact) {
    if (!running) return null;
    const current = [...steps]
      .reverse()
      .find((step) => step.status === "running");
    return (
      <div className="status-line reader-status">
        <span className="status-dot" />
        {current?.label || "在翻书"}
      </div>
    );
  }

  return (
    <section className={`process-panel ${running ? "is-running" : ""}`}>
      <button
        type="button"
        className="process-head"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        <span className="process-kicker">
          {running ? "正在读" : "过程"}
        </span>
        <span className="process-summary">
          {processSummary(steps, running, liveElapsed)}
        </span>
        <span className="process-toggle">{open ? "收起" : "展开"}</span>
      </button>
      {open && (
        <div className="process-body">
          {reasoning?.trim() && (
            <div className="process-reasoning">
              <div className="process-label">思路</div>
              <pre>{reasoning}</pre>
            </div>
          )}
          {!reasoning?.trim() && steps.length > 0 && (
            <div className="process-no-reasoning">
              这次模型没有返回思考内容，只记录了动作。
            </div>
          )}
          {steps.length > 0 && (
            <ol className="process-steps">
              {steps.map((step) => (
                <li
                  key={step.id}
                  className={`process-step is-${step.status}`}
                >
                  <span className="process-dot" />
                  <span className="process-label">{step.label}</span>
                  {step.detail && (
                    <span className="process-detail">{step.detail}</span>
                  )}
                  {step.status === "done" &&
                    typeof step.elapsed_ms === "number" &&
                    step.elapsed_ms > 0 && (
                      <span className="process-time">
                        {(step.elapsed_ms / 1000).toFixed(1)}s
                      </span>
                    )}
                </li>
              ))}
            </ol>
          )}
        </div>
      )}
    </section>
  );
}

const MessageRow = memo(function MessageRow({
  message,
  readerMode,
  onCitations,
}: {
  message: ChatMessage;
  readerMode: boolean;
  onCitations: (citations: Citation[]) => void;
}) {
  if (message.role === "user") {
    return (
      <div className="message-row user">
        <div className="user-bubble">{message.content}</div>
      </div>
    );
  }
  const citations = uniqueCitations(message.citations);
  const visibleCitations = readerMode ? readerCitations(citations) : citations;
  const quoted = visibleCitations.filter(
    (citation) => citation.kind === "quoted",
  );
  const interrupted =
    message.status === "failed" ||
    message.status === "error" ||
    message.status === "cancelled";
  return (
    <div className="message-row assistant">
      <div className="assistant-mark">书</div>
      <div className="assistant-body">
        {(message.process?.length || message.reasoning?.trim()) && (
          <ProcessPanel
            steps={message.process ?? []}
            reasoning={message.reasoning}
            running={false}
            forceOpen={interrupted}
            compact={readerMode}
            elapsedMs={message.elapsedMs}
          />
        )}
        <div className={`assistant-text ${message.error ? "is-error" : ""}`}>
          <RichText text={message.content} />
        </div>
        {visibleCitations.length > 0 && (
          <button
            className="citation-link"
            onClick={() => onCitations(visibleCitations)}
          >
            {readerMode
              ? `引用 ${visibleCitations.length} 处`
              : quoted.length > 0
                ? `引用 ${quoted.length} · 查过 ${
                    visibleCitations.length - quoted.length
                  }`
                : `原文 · ${visibleCitations.length} 处`}
          </button>
        )}
        {readerMode &&
          citations.length > 0 &&
          visibleCitations.length === 0 && (
            <span className="citation-note">本轮未引用原句</span>
          )}
        {readerMode &&
          !interrupted &&
          message.observedSpans === 0 &&
          message.content.trim() && (
            <span className="citation-note">本轮未查原文</span>
          )}
        {readerMode &&
          message.content.includes("按记忆保留") && (
            <span className="citation-note">
              本轮有引文未回读原文
            </span>
          )}
        {message.staleCorpus && (
          <div className="message-note">
            这条回答基于旧正文，替换后仅作历史保留。
          </div>
        )}
        {message.status === "cancelled" &&
          !message.content.includes("（已停止") && (
            <div className="message-note">这次已停止。</div>
          )}
        {(message.status === "failed" || message.status === "error") && (
          <div className="message-note">
            这次没有答好。
            {message.errorDetail
              ? `（${message.errorDetail.slice(0, 120)}）`
              : ""}
          </div>
        )}
      </div>
    </div>
  );
});

function AskCard({
  ask,
  disabled,
  onAnswer,
  onFocusInput,
}: {
  ask: Ask;
  disabled: boolean;
  onAnswer: (answer: string) => void;
  onFocusInput: () => void;
}) {
  return (
    <div className="ask-card">
      <div className="ask-label">想先确认一下</div>
      <div className="ask-question">{ask.question}</div>
      {ask.options && ask.options.length > 0 && (
        <div className="ask-options">
          {ask.options.map((option) => {
            const isOther = option.trim().startsWith("其他");
            return (
              <button
                key={option}
                className="btn btn-quiet"
                disabled={disabled}
                title={isOther ? "在下面的输入框里说" : undefined}
                onClick={() =>
                  isOther ? onFocusInput() : onAnswer(option)
                }
              >
                {option}
              </button>
            );
          })}
        </div>
      )}
      <div className="ask-hint">也可以直接在下面回答。</div>
    </div>
  );
}

function CitationDrawer({
  bookId,
  citations,
  readerMode,
  onClose,
}: {
  bookId: string;
  citations: Citation[];
  readerMode: boolean;
  onClose: () => void;
}) {
  const [index, setIndex] = useState(0);
  const citation = citations[Math.min(index, citations.length - 1)];
  const [text, setText] = useState(citation.text);
  const [title, setTitle] = useState(citation.title);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [mismatch, setMismatch] = useState(false);
  const drawerRef = useRef<HTMLElement>(null);
  const closeRef = useRef<HTMLButtonElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement
        ? document.activeElement
        : null;
    closeRef.current?.focus();
    return () => {
      const previous = previousFocusRef.current;
      if (previous?.isConnected) previous.focus();
    };
  }, []);

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") {
        onClose();
        return;
      }
      if (event.key !== "Tab" || !drawerRef.current) return;
      const focusable = Array.from(
        drawerRef.current.querySelectorAll<HTMLElement>(
          'button:not([disabled]), [href], input, select, textarea, [tabindex]:not([tabindex="-1"])',
        ),
      ).filter((element) => element.offsetParent !== null);
      if (focusable.length === 0) return;
      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    setError("");
    setMismatch(false);
    readChapter(
      bookId,
      citation.chapter,
      citation.line,
      citation.end,
    )
      .then((data) => {
        if (cancelled) return;
        const expected = normalizeCitationText(citation.text);
        const fetched = normalizeCitationText(data.text);
        setMismatch(Boolean(expected) && !fetched.includes(expected));
        setText(data.text);
        setTitle(data.title || citation.title);
      })
      .catch((exc) => {
        if (cancelled) return;
        setError(exc instanceof Error ? exc.message : "读不到这一段。");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [bookId, citation]);

  return (
    <div className="drawer-layer" role="dialog" aria-modal="true" aria-label="原文引用">
      <button
        className="drawer-backdrop"
        onClick={onClose}
        aria-label="关闭"
        tabIndex={-1}
      />
      <aside className="citation-drawer" ref={drawerRef}>
        <div className="drawer-head">
          <div>
            <div className="drawer-kicker">原文</div>
            <div className="drawer-title">{title}</div>
          </div>
          <button
            className="icon-btn"
            onClick={onClose}
            aria-label="关闭"
            ref={closeRef}
          >
            ×
          </button>
        </div>
        {citations.length > 1 && (
          <div className="citation-switch">
            {citations.map((item, itemIndex) => (
              <button
                key={`${item.chapter}:${item.line}:${itemIndex}`}
                className={itemIndex === index ? "is-active" : ""}
                onClick={() => setIndex(itemIndex)}
              >
                {item.title || `第 ${item.chapter} 章`} · 第 {item.line} 行
              </button>
            ))}
          </div>
        )}
        <div className="drawer-meta">
          {citation.title || `第 ${citation.chapter} 章`} · 第 {citation.line} 行起
          {!readerMode &&
            (citation.kind === "quoted" ? " · 回答引用" : " · 本轮查过")}
          {citations.length > 1
            ? ` · 第 ${index + 1} / ${citations.length} 处`
            : ""}
        </div>
        {loading ? (
          <div className="drawer-loading">正在翻原文…</div>
        ) : error ? (
          <div className="inline-error">{error}</div>
        ) : mismatch ? (
          <div className="inline-error">
            引用与当前正文不一致，可能来自旧正文。
          </div>
        ) : (
          <>
            {citation.text && (
              <div className="drawer-quote">{citation.text}</div>
            )}
            <pre className="drawer-text">{text}</pre>
          </>
        )}
        <div className="drawer-foot">引用只用于回到原文；不是替你下结论。</div>
      </aside>
    </div>
  );
}

export default function ChatView({ detail, labMode, onBack }: Props) {
  const book = detail.book;
  const [sessions, setSessions] = useState<SessionMeta[]>([]);
  const [activeSession, setActiveSession] = useState<SessionMeta | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [draft, setDraft] = useState("");
  const [streaming, setStreaming] = useState(false);
  const [cancelling, setCancelling] = useState(false);
  const [loadingSession, setLoadingSession] = useState(false);
  const [streamingText, setStreamingText] = useState("");
  const [streamingNarration, setStreamingNarration] = useState("");
  const [streamingReasoning, setStreamingReasoning] = useState("");
  const [streamingProcess, setStreamingProcess] = useState<ProcessStep[]>([]);
  const [streamingElapsed, setStreamingElapsed] = useState(0);
  const [status, setStatus] = useState("");
  const [pendingAsk, setPendingAsk] = useState<Ask | null>(null);
  const [error, setError] = useState("");
  const [retryText, setRetryText] = useState("");
  const [stoppedText, setStoppedText] = useState("");
  const [selectedCitations, setSelectedCitations] = useState<Citation[] | null>(
    null,
  );
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const [contextInfo, setContextInfo] = useState<ContextInfo | null>(null);
  const [contextOpen, setContextOpen] = useState(false);
  const [staleHistory, setStaleHistory] = useState(false);
  const [knowledgeOpen, setKnowledgeOpen] = useState(false);
  const [compacting, setCompacting] = useState(false);
  const [confirmCompact, setConfirmCompact] = useState(false);
  const [compactNotice, setCompactNotice] = useState("");
  const [contextError, setContextError] = useState("");
  const [followScroll, setFollowScroll] = useState(true);
  const loadGenerationRef = useRef(0);
  const abortRef = useRef<AbortController | null>(null);
  const messagesRef = useRef<HTMLDivElement>(null);
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const streamBufferRef = useRef("");
  const streamFrameRef = useRef<number | null>(null);
  const streamingNarrationRef = useRef("");
  const reasoningBufferRef = useRef("");
  const reasoningFrameRef = useRef<number | null>(null);
  const streamingProcessRef = useRef<ProcessStep[]>([]);
  const streamingReasoningRef = useRef("");
  const streamingTextRef = useRef("");
  const unansweredUserRef = useRef<string | null>(null);
  const lastEventIdRef = useRef(0);
  const activeTurnRef = useRef<{
    text: string;
    fromAsk: boolean;
    askBefore: Ask | null;
  } | null>(null);

  const refreshContext = useCallback(async (sessionId: string) => {
    const generation = loadGenerationRef.current;
    try {
      const info = await getSessionContext(sessionId);
      if (generation === loadGenerationRef.current) {
        setContextInfo(info);
      }
    } catch {
      if (generation === loadGenerationRef.current) {
        setContextInfo(null);
      }
    }
  }, []);

  const loadSession = useCallback(async (sessionId: string) => {
    const generation = ++loadGenerationRef.current;
    setLoadingSession(true);
    const data = await getSession(sessionId);
    if (generation !== loadGenerationRef.current) return;
    setActiveSession(data.session);
    setFollowScroll(true);
    setContextOpen(false);
    setConfirmCompact(false);
    setCompactNotice("");
    setContextError("");
    const turns = data.turns ?? [];
    const visibleTurns = turns.filter((turn, turnIndex) => {
      if (turn.status !== "cancelled" && turn.status !== "error") {
        return true;
      }
      const next = turns[turnIndex + 1];
      return !next || next.question.trim() !== turn.question.trim();
    });
    if (visibleTurns.length > 0) {
      const mapped: ChatMessage[] = [];
      visibleTurns.forEach((turn, turnIndex) => {
        mapped.push({
          id: `${sessionId}-u-${turnIndex}`,
          role: "user",
          content: turn.question,
        });
        if (turn.answer) {
          mapped.push({
            id: `${sessionId}-a-${turnIndex}`,
            role: "assistant",
            content:
              turn.status === "cancelled"
                ? turn.answer && turn.answer !== "（已停止）"
                  ? turn.answer
                  : "（已停止）"
                : turn.answer,
            citations: turn.citations,
            staleCorpus: turn.stale_corpus,
            observedSpans: turn.observed_spans ?? undefined,
            status: turn.status,
            errorDetail: turn.error,
            process: turn.process,
            reasoning: turn.reasoning,
            elapsedMs: turn.elapsed_ms,
            timings: turn.timings,
            protocol: turn.protocol,
            turnId: turn.turn_id,
          });
        } else if (turn.ask) {
          const isPending =
            Boolean(data.pending_ask) &&
            turnIndex === visibleTurns.length - 1;
          if (!isPending) {
            mapped.push({
              id: `${sessionId}-a-${turnIndex}`,
              role: "assistant",
              content: turn.ask.question,
            });
          }
        } else if (
          (turn.status === "cancelled" || turn.status === "error") &&
          (turn.process?.length || turn.reasoning?.trim())
        ) {
          mapped.push({
            id: `${sessionId}-a-${turnIndex}`,
            role: "assistant",
            content:
              turn.status === "cancelled"
                ? "（已停止）"
                : "（这次没有答完）",
            status: turn.status,
            process: turn.process,
            reasoning: turn.reasoning,
            error: turn.status === "error",
          });
        }
      });
      setMessages(mapped);
    } else {
      setMessages(
        data.messages.map((message, index) => ({
          ...message,
          id: `${sessionId}-${index}`,
        })),
      );
    }
    setPendingAsk(data.pending_ask);
    setStaleHistory(
      turns.some((turn) => Boolean(turn.stale_corpus)),
    );
    setError("");
    setStatus("");
    setStoppedText("");
    setRetryText("");
    const lastVisible = visibleTurns[visibleTurns.length - 1];
    if (lastVisible?.status === "cancelled") {
      setStoppedText(lastVisible.question);
    } else if (lastVisible?.status === "error") {
      setRetryText(lastVisible.question);
      setError("这次没有答好。");
    }
    setLoadingSession(false);
    if (labMode) void refreshContext(sessionId);
  }, [labMode, refreshContext]);

  useEffect(() => {
    if (book.status !== "ready") return;
    let cancelled = false;
    (async () => {
      try {
        const list = await listSessions(book.id);
        if (cancelled) return;
        if (list.length) {
          setSessions(list);
          const preferred =
            list.find(
              (session) =>
                (session.answered_count ?? session.message_count) > 0,
            ) ?? list[0];
          await loadSession(preferred.id);
        } else {
          const created = await createSession(book.id);
          if (cancelled) return;
          setSessions([created]);
          await loadSession(created.id);
        }
      } catch (exc) {
        if (!cancelled) {
          setLoadingSession(false);
          setError(exc instanceof Error ? exc.message : "会话加载失败。");
        }
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [book.id, book.status, loadSession]);

  useEffect(() => {
    const container = messagesRef.current;
    if (!container || !followScroll) return;
    container.scrollTop = container.scrollHeight;
  }, [
    messages,
    status,
    streamingText,
    streamingReasoning,
    streamingProcess,
    streamingElapsed,
    pendingAsk,
    followScroll,
  ]);

  useEffect(() => {
    const area = inputRef.current;
    if (!area) return;
    area.style.height = "0px";
    area.style.height = `${Math.min(area.scrollHeight, 180)}px`;
    area.style.overflowY = area.scrollHeight > 180 ? "auto" : "hidden";
  }, [draft]);

  const appendStreamText = (text: string) => {
    streamBufferRef.current += text;
    streamingTextRef.current = streamBufferRef.current;
    if (streamFrameRef.current !== null) return;
    streamFrameRef.current = window.requestAnimationFrame(() => {
      streamFrameRef.current = null;
      setStreamingText(streamBufferRef.current);
    });
  };

  const clearStreamText = () => {
    if (streamFrameRef.current !== null) {
      window.cancelAnimationFrame(streamFrameRef.current);
      streamFrameRef.current = null;
    }
    streamBufferRef.current = "";
    streamingTextRef.current = "";
    setStreamingText("");
  };

  const commitNarration = () => {
    const text = streamingTextRef.current.trim();
    if (!text) return;
    const prior = streamingNarrationRef.current.trim();
    const next = prior ? `${prior}\n\n${text}` : text;
    streamingNarrationRef.current = next;
    setStreamingNarration(next);
    clearStreamText();
  };

  const clearNarration = () => {
    streamingNarrationRef.current = "";
    setStreamingNarration("");
  };

  const appendReasoning = (text: string) => {
    reasoningBufferRef.current += text;
    streamingReasoningRef.current = reasoningBufferRef.current;
    if (reasoningFrameRef.current !== null) return;
    reasoningFrameRef.current = window.requestAnimationFrame(() => {
      reasoningFrameRef.current = null;
      setStreamingReasoning(reasoningBufferRef.current);
    });
  };

  const clearReasoning = () => {
    if (reasoningFrameRef.current !== null) {
      window.cancelAnimationFrame(reasoningFrameRef.current);
      reasoningFrameRef.current = null;
    }
    reasoningBufferRef.current = "";
    streamingReasoningRef.current = "";
    setStreamingReasoning("");
  };

  const updateProcess = (step: ProcessStep) => {
    setStreamingProcess((current) => {
      const index = current.findIndex((item) => item.id === step.id);
      const next =
        index >= 0
          ? current.map((item, itemIndex) =>
              itemIndex === index ? step : item,
            )
          : [...current, step];
      streamingProcessRef.current = next;
      return next;
    });
  };

  const clearProcess = () => {
    streamingProcessRef.current = [];
    setStreamingProcess([]);
  };

  const clearLiveTurn = () => {
    clearStreamText();
    clearNarration();
    clearReasoning();
    clearProcess();
    setStreamingElapsed(0);
  };

  const freezeLiveTurn = (state: "failed" | "cancelled") => {
    const narration = streamingNarrationRef.current.trim();
    const text = streamingTextRef.current.trim();
    const combined = [narration, text].filter(Boolean).join("\n\n");
    const reasoning = streamingReasoningRef.current;
    const process = [...streamingProcessRef.current];
    if (!combined && !reasoning.trim() && !process.length) return;
    setMessages((current) => [
      ...current,
      {
        id: newId("a"),
        role: "assistant",
        content:
          state === "cancelled"
            ? combined
              ? `${combined}\n\n（已停止，未完成）`
              : "（已停止）"
            : combined || "（这次没有答完）",
        process,
        reasoning,
        status: state,
        error: state === "failed",
      },
    ]);
    clearLiveTurn();
  };

  const chooseSession = async (session: SessionMeta) => {
    if (streaming || cancelling || loadingSession) return;
    setSidebarOpen(false);
    setLoadingSession(true);
    try {
      await loadSession(session.id);
    } catch (exc) {
      setLoadingSession(false);
      setError(exc instanceof Error ? exc.message : "会话加载失败。");
    }
  };

  const startNewSession = async () => {
    if (streaming || cancelling || loadingSession) return;
    setLoadingSession(true);
    try {
      const created = await createSession(book.id);
      setSessions((current) => [created, ...current]);
      setMessages([]);
      setPendingAsk(null);
      setError("");
      setStatus("");
      setStoppedText("");
      setRetryText("");
      setDraft("");
      await loadSession(created.id);
      setSidebarOpen(false);
      inputRef.current?.focus();
    } catch (exc) {
      setLoadingSession(false);
      setError(exc instanceof Error ? exc.message : "新对话创建失败。");
    }
  };

  const runTurn = async (
    text: string,
    appendUser: boolean,
    source: "composer" | "ask" | "retry" = "composer",
  ) => {
    if (!activeSession || streaming || cancelling || !text.trim()) return;
    setFollowScroll(true);
    const clean = text.trim();
    const askBefore = pendingAsk;
    const orphanId = appendUser ? unansweredUserRef.current : null;
    let userMessageId: string | null = null;
    if (appendUser) {
      userMessageId = newId("u");
      unansweredUserRef.current = userMessageId;
    }
    activeTurnRef.current = {
      text: clean,
      fromAsk: source === "ask",
      askBefore,
    };

    setError("");
    setRetryText("");
    setStoppedText("");
    setStatus("在翻书");
    clearLiveTurn();
    setPendingAsk(null);
    setDraft("");
    setStreaming(true);
    if (appendUser && userMessageId) {
      setMessages((current) => {
        const base = orphanId
          ? current.filter((message) => message.id !== orphanId)
          : current;
        return [
          ...base,
          ...(askBefore
            ? [
                {
                  id: newId("a"),
                  role: "assistant" as const,
                  content: askBefore.question,
                },
              ]
            : []),
          { id: userMessageId!, role: "user" as const, content: clean },
        ];
      });
    }

    const turnId =
      typeof crypto !== "undefined" && crypto.randomUUID
        ? crypto.randomUUID()
        : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2)}`;
    lastEventIdRef.current = 0;

    const controller = new AbortController();
    abortRef.current = controller;
    let terminal = false;
    const handleEvent = (event: StreamEvent) => {
      if (event.id && event.id > lastEventIdRef.current) {
        lastEventIdRef.current = event.id;
      }
      if (controller.signal.aborted || terminal) return;
      if (event.kind === "status") {
          setStatus(event.data.message);
        } else if (event.kind === "delta") {
          appendStreamText(event.data.text);
        } else if (event.kind === "narration_commit") {
          commitNarration();
        } else if (event.kind === "delta_reset") {
          clearStreamText();
        } else if (event.kind === "reasoning") {
          appendReasoning(event.data.text);
        } else if (event.kind === "process") {
          updateProcess(event.data.step);
        } else if (event.kind === "heartbeat") {
          setStreamingElapsed(event.data.elapsed_ms);
        } else if (event.kind === "done") {
          terminal = true;
          const data = event.data;
          unansweredUserRef.current = null;
          activeTurnRef.current = null;
          if (data.ask && !data.answer) {
            setPendingAsk(data.ask);
          } else {
            setMessages((current) => [
              ...current,
              {
                id: newId("a"),
                role: "assistant",
                content: data.answer || "（这次没有返回内容）",
                citations: data.citations,
                observedSpans: data.observed_spans,
                status: data.status,
                process: data.process,
                reasoning: data.reasoning,
                elapsedMs: data.elapsed_ms,
                timings: data.timings,
                protocol: data.protocol,
                turnId: data.turn_id || turnId,
              },
            ]);
            setPendingAsk(data.ask);
          }
          clearLiveTurn();
          setStatus("");
          if (data.status === "failed") {
            setError("这次没有答好，可以重试。");
            setRetryText(clean);
          }
          setSessions((current) =>
            current.map((session) =>
              session.id === activeSession.id
                ? {
                    ...session,
                    message_count: session.message_count + 1,
                    answered_count:
                      data.status !== "cancelled" &&
                      data.status !== "error"
                        ? (session.answered_count ?? 0) + 1
                        : session.answered_count,
                    title:
                      session.title === "新对话"
                        ? clean.replace(/\s+/g, " ").slice(0, 28)
                        : session.title,
                  }
                : session,
            ),
          );
          if (labMode) void refreshContext(activeSession.id);
        } else if (event.kind === "cancelled") {
          terminal = true;
          freezeLiveTurn("cancelled");
          setStoppedText(clean);
          setStatus("");
        } else if (event.kind === "error") {
          terminal = true;
          freezeLiveTurn("failed");
          setError(errorMessage(event.data));
          setRetryText(clean);
          setStatus("");
        }
    };

    try {
      let attempt = 0;
      let resumed = false;
      while (!terminal) {
        try {
          const result = resumed
            ? await resumeTurnStream(
                activeSession.id,
                turnId,
                lastEventIdRef.current,
                controller.signal,
                handleEvent,
              )
            : await streamMessage(
                activeSession.id,
                clean,
                turnId,
                lastEventIdRef.current,
                controller.signal,
                handleEvent,
              );
          lastEventIdRef.current = Math.max(
            lastEventIdRef.current,
            result.lastEventId,
          );
          if (result.terminal) {
            terminal = true;
            break;
          }
          throw new Error("连接中断了，请重试。");
        } catch (exc) {
          if (controller.signal.aborted) throw exc;
          if (terminal) break;
          if (
            exc instanceof Error &&
            exc.message === "TURN_NOT_FOUND"
          ) {
            clearLiveTurn();
            lastEventIdRef.current = 0;
            resumed = false;
            continue;
          }
          if (
            exc instanceof Error &&
            /正在处理中|turn_id 已|消息不能为空|turn_id 格式/.test(
              exc.message,
            )
          ) {
            throw exc;
          }
          attempt += 1;
          if (attempt > 3) throw exc;
          setStatus("正在重连…");
          await new Promise((resolve) =>
            window.setTimeout(resolve, Math.min(1000 * attempt, 4000)),
          );
          resumed = true;
        }
      }
    } catch (exc) {
      if (exc instanceof DOMException && exc.name === "AbortError") {
        freezeLiveTurn("cancelled");
        const turn = activeTurnRef.current;
        if (turn) setStoppedText(turn.text);
      } else {
        freezeLiveTurn("failed");
        const message =
          exc instanceof Error && exc.message !== "Failed to fetch"
            ? exc.message
            : "连接断了。你的消息还在，可以重试。";
        setError(message);
        setRetryText(clean);
      }
    } finally {
      abortRef.current = null;
      unansweredUserRef.current = null;
      setStreaming(false);
      clearLiveTurn();
      setStatus("");
      window.requestAnimationFrame(() => {
        if (document.querySelector(".drawer-layer")) return;
        inputRef.current?.focus();
      });
    }
  };

  const stop = () => {
    const turn = activeTurnRef.current;
    freezeLiveTurn("cancelled");
    if (turn) setStoppedText(turn.text);
    if (activeSession && turn) {
      const sessionId = activeSession.id;
      setCancelling(true);
      void cancelSession(sessionId)
        .then(async (result) => {
          try {
            setSessions(await listSessions(book.id));
            if (result.settled) {
              await loadSession(sessionId);
            }
          } catch {
            setLoadingSession(false);
            // Keep the current list; the conversation state is already local.
          }
        })
        .catch((exc) => {
          setError(
            exc instanceof Error ? exc.message : "停止请求失败了。",
          );
        })
        .finally(() => setCancelling(false));
    }
    abortRef.current?.abort();
    abortRef.current = null;
    setStreaming(false);
    setStatus("");
  };

  const compactNow = async () => {
    if (!activeSession || streaming || compacting) return;
    setCompacting(true);
    setContextError("");
    setCompactNotice("");
    try {
      const result = await compactSession(activeSession.id);
      if (result.compacted) {
        const notice = `已压缩：${formatTokens(
          result.before_tokens,
        )} → ${formatTokens(result.after_tokens)} token`;
        await loadSession(activeSession.id);
        setCompactNotice(notice);
        setContextOpen(true);
      } else {
        setCompactNotice(result.reason || "没有可压缩的内容");
      }
      setConfirmCompact(false);
    } catch (exc) {
      setLoadingSession(false);
      setContextError(
        exc instanceof Error ? exc.message : "压缩失败，请稍后再试。",
      );
    } finally {
      setCompacting(false);
    }
  };

  const ready = book.status === "ready";
  const profile = detail.profile;
  const reader = detail.reader_profile;
  const starters = starterPrompts(detail);
  const visibleSessions = labMode
    ? sessions
    : sessions.filter(
        (session) =>
          (session.answered_count ?? session.message_count) > 0 ||
          session.id === activeSession?.id,
      );
  const contextPercent = contextInfo
    ? Math.min(
        100,
        Math.max(
          0,
          (contextInfo.tokens / Math.max(1, contextInfo.budget.context_tokens)) *
            100,
        ),
      )
    : 0;

  if (!ready) {
    return (
      <div className="reading-shell">
        <header className="chat-header">
          <button className="text-btn" onClick={onBack}>
            ← 书房
          </button>
          <div className="chat-title-wrap">
            <div className="chat-title">{book.title}</div>
            <div className="chat-meta">先读一遍</div>
          </div>
        </header>
        <main className="reading-state">
          <div className="reading-pulse" />
          <h1>正在切章、建立索引</h1>
          <p>正在识别编码、切章、建立原文索引。</p>
          <div className="reading-meta">
            {book.chapter_count
              ? `${book.chapter_count} 节 · ${book.char_count.toLocaleString("zh-CN")} 字`
              : "稍等片刻"}
          </div>
          {book.error && <div className="inline-error">{book.error}</div>}
        </main>
      </div>
    );
  }

  return (
    <div className="chat-shell">
      {sidebarOpen && (
        <button
          className="sidebar-backdrop"
          aria-label="关闭会话列表"
          onClick={() => setSidebarOpen(false)}
        />
      )}
      <aside className={`sidebar ${sidebarOpen ? "is-open" : ""}`}>
        <div className="sidebar-top">
          <button className="text-btn" onClick={onBack}>
            ← 书房
          </button>
          <button className="icon-btn mobile-close" onClick={() => setSidebarOpen(false)}>
            ×
          </button>
        </div>
        <div className="sidebar-book">
          <div className="sidebar-kicker">正在聊</div>
          <div className="sidebar-title">{book.title}</div>
          <div className="sidebar-meta">
            {book.author || "佚名"} · {book.chapter_count} 节
          </div>
        </div>
        <button className="btn btn-primary wide" onClick={() => void startNewSession()}>
          新对话
        </button>
        <div className="session-list">
          {visibleSessions.map((session) => (
            <button
              key={session.id}
              className={`session-row ${
                session.id === activeSession?.id ? "is-active" : ""
              }`}
              onClick={() => void chooseSession(session)}
            >
              <span className="session-title">
                {session.title.trim() === "新对话"
                  ? "旧对话"
                  : session.title}
              </span>
              <span className="session-meta">
                {session.answered_count ?? session.message_count} 轮
              </span>
            </button>
          ))}
        </div>
        {labMode && profile && (
          <div className="sidebar-profile">
            <div className="sidebar-kicker">这本书的阅读档案</div>
            {profile.genre && <div>{profile.genre}</div>}
            {profile.cast.length > 0 && (
              <div className="profile-line">
                {profile.cast.slice(0, 5).map((person) => person.name).join("、")}
              </div>
            )}
            {reader && reader.boundaries.length > 0 && (
              <div className="profile-line muted">{reader.boundaries[0]}</div>
            )}
            {reader && reader.preferences.length > 0 && (
              <div className="profile-line muted">
                {reader.preferences[0]}
              </div>
            )}
          </div>
        )}
      </aside>

      <main className="chat-main">
        <header className="chat-header">
          <button
            className="icon-btn mobile-menu"
            onClick={() => setSidebarOpen(true)}
            aria-label="打开会话"
          >
            ☰
          </button>
          <div className="chat-title-wrap">
            <div className="chat-title">{book.title}</div>
            <div className="chat-meta">
              {book.author || "佚名"} · {book.chapter_count} 节
            </div>
          </div>
          {labMode && (
            <div className="chat-header-right">
              <span className="ready-dot" />
              <span className="header-mode">
                {profile?.confidence
                  ? `阅读档案 ${confidenceLabel(profile.confidence)}`
                  : "通用阅读模式"}
              </span>
              <button
                type="button"
                className="context-chip knowledge-chip"
                title="查看 Wiki、阅读策略、探针和评测"
                onClick={() => {
                  setKnowledgeOpen(true);
                  setContextOpen(false);
                }}
              >
                <span className="context-chip-label">知识</span>
                <strong>库</strong>
              </button>
              <button
                type="button"
                className={`context-chip ${contextOpen ? "is-open" : ""}`}
                aria-expanded={contextOpen}
                title="查看上下文预算和压缩"
                onClick={() => {
                  setContextOpen((value) => !value);
                  setConfirmCompact(false);
                  setCompactNotice("");
                  setContextError("");
                }}
              >
                <span className="context-chip-label">上下文</span>
                <strong>
                  {contextInfo ? `${Math.round(contextPercent)}%` : "…"}
                </strong>
                <span className="context-track">
                  <span style={{ width: `${contextPercent}%` }} />
                </span>
              </button>
            </div>
          )}
          {labMode && contextOpen && (
            <section className="context-panel" aria-label="上下文预算">
              <div className="context-panel-head">
                <div>
                  <div className="context-kicker">上下文</div>
                  <div className="context-title">
                    {contextInfo
                      ? `${formatTokens(
                          contextInfo.tokens,
                        )} / ${formatTokens(
                          contextInfo.budget.context_tokens,
                        )} token`
                      : "正在读取用量"}
                  </div>
                </div>
                <button
                  type="button"
                  className="icon-btn"
                  aria-label="关闭上下文面板"
                  onClick={() => setContextOpen(false)}
                >
                  ×
                </button>
              </div>
              {contextInfo ? (
                <>
                  <div className="context-meter">
                    <span style={{ width: `${contextPercent}%` }} />
                  </div>
                  <div className="context-grid">
                    <div>
                      <span>压缩线</span>
                      <strong>
                        {formatTokens(contextInfo.budget.compact_at_tokens)}
                      </strong>
                    </div>
                    <div>
                      <span>最近保留</span>
                      <strong>
                        {formatTokens(contextInfo.budget.keep_recent_tokens)}
                      </strong>
                    </div>
                    <div>
                      <span>工具结果</span>
                      <strong>
                        {formatTokens(contextInfo.budget.tool_result_tokens)}
                      </strong>
                    </div>
                    <div>
                      <span>输出预留</span>
                      <strong>
                        {formatTokens(contextInfo.budget.output_reserve_tokens)}
                      </strong>
                    </div>
                  </div>
                  {contextInfo.last_compaction && (
                    <div className="context-last">
                      <span>上次压缩</span>
                      <strong>
                        {formatTokens(
                          contextInfo.last_compaction.before_tokens,
                        )}{" "}
                        →{" "}
                        {formatTokens(
                          contextInfo.last_compaction.after_tokens,
                        )}{" "}
                        token
                      </strong>
                      {contextInfo.last_compaction.manual === false && (
                        <em>自动</em>
                      )}
                    </div>
                  )}
                  <div className="context-actions">
                    {!confirmCompact ? (
                      <button
                        type="button"
                        className="btn btn-quiet"
                        disabled={
                          streaming ||
                          compacting ||
                          !contextInfo.turns ||
                          !activeSession
                        }
                        onClick={() => setConfirmCompact(true)}
                      >
                        压缩到现在
                      </button>
                    ) : (
                      <>
                        <div className="context-confirm">
                          会保留最近{" "}
                          {formatTokens(
                            contextInfo.budget.keep_recent_tokens,
                          )}{" "}
                          token 的对话，原始消息不删除。
                        </div>
                        <button
                          type="button"
                          className="btn btn-primary"
                          disabled={compacting}
                          onClick={() => void compactNow()}
                        >
                          {compacting ? "压缩中…" : "确认压缩"}
                        </button>
                        <button
                          type="button"
                          className="btn btn-quiet"
                          disabled={compacting}
                          onClick={() => setConfirmCompact(false)}
                        >
                          取消
                        </button>
                      </>
                    )}
                  </div>
                  {compactNotice && (
                    <div className="context-notice">{compactNotice}</div>
                  )}
                  {contextError && (
                    <div className="inline-error">{contextError}</div>
                  )}
                </>
              ) : (
                <div className="context-empty">
                  还拿不到用量；确认模型配置后刷新试试。
                </div>
              )}
            </section>
          )}
        </header>

        {book.error && <div className="chat-setup-error">{book.error}</div>}
        {staleHistory && (
          <div className="stale-banner">
            这个会话含旧正文历史，新提问不会带入旧轮次。建议新建对话。
          </div>
        )}

        <div
          className="messages"
          ref={messagesRef}
          onScroll={(event) => {
            const container = event.currentTarget;
            const nearBottom =
              container.scrollHeight -
                container.scrollTop -
                container.clientHeight <
              80;
            setFollowScroll(nearBottom);
          }}
        >
          {messages.length === 0 && (
            <div className="empty-chat">
              <div className="empty-kicker">从这里开始</div>
              <h1>想聊哪一段？</h1>
              <p>不用先总结全书。说一个人、一个场景，或者一个你不确定的地方。</p>
              <div className="starter-list">
                {starters.map((starter) => (
                  <button
                    key={starter}
                    className="starter"
                    onClick={() => void runTurn(starter, true, "composer")}
                  >
                    {starter}
                  </button>
                ))}
              </div>
            </div>
          )}

          {messages.map((message) => (
            <MessageRow
              key={message.id}
              message={message}
              readerMode={!labMode}
              onCitations={setSelectedCitations}
            />
          ))}

          {pendingAsk && (
            <AskCard
              ask={pendingAsk}
              disabled={streaming}
              onAnswer={(answer) => void runTurn(answer, true, "ask")}
              onFocusInput={() => inputRef.current?.focus()}
            />
          )}

          {streaming && (
            <div className="message-row assistant pending-row">
              <div className="assistant-mark">书</div>
              <div className="assistant-body">
                <ProcessPanel
                  steps={streamingProcess}
                  reasoning={streamingReasoning}
                  running
                  compact={!labMode}
                  elapsedMs={streamingElapsed}
                />
                {streamingNarration && (
                  <div className="assistant-text narration-text">
                    <RichText text={streamingNarration} />
                  </div>
                )}
                {streamingText && (
                  <div className="assistant-text">
                    <RichText text={streamingText} />
                  </div>
                )}
                {!streamingProcess.length && !streamingReasoning && (
                  <div className="status-line">
                    <span className="status-dot" />
                    {status || "在翻书"}
                  </div>
                )}
              </div>
            </div>
          )}

          {error && (
            <div className="error-banner">
              <span>{error}</span>
              {retryText && (
                <button
                  className="btn btn-quiet"
                  disabled={cancelling}
                  onClick={() => void runTurn(retryText, false, "retry")}
                >
                  重试
                </button>
              )}
            </div>
          )}

          {stoppedText && !streaming && (
            <div className="stopped-banner">
              <span>这轮停在这里，要继续吗？</span>
              <button
                className="btn btn-quiet"
                disabled={cancelling}
                onClick={() => void runTurn(stoppedText, false, "retry")}
              >
                继续
              </button>
            </div>
          )}
        </div>

        <div className="composer-wrap">
          <div className="composer">
            <textarea
              ref={inputRef}
              value={draft}
              onChange={(event) => setDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.nativeEvent.isComposing) return;
                if (event.key === "Enter" && !event.shiftKey) {
                  event.preventDefault();
                  void runTurn(
                    draft,
                    true,
                    pendingAsk ? "ask" : "composer",
                  );
                }
              }}
              placeholder={
                pendingAsk
                  ? "回答上面的问题，或者直接说你自己的想法…"
                  : "问一个人、一段情节，或者一个你拿不准的地方…"
              }
              rows={1}
              disabled={streaming}
            />
            <div className="composer-actions">
              {streaming ? (
                <button className="btn btn-quiet" onClick={stop}>
                  停止
                </button>
              ) : (
                <button
                  className="btn btn-primary"
                  onClick={() =>
                    void runTurn(draft, true, pendingAsk ? "ask" : "composer")
                  }
                  disabled={!draft.trim() || cancelling}
                >
                  发送
                </button>
              )}
            </div>
          </div>
          <div className="composer-hint">
            Enter 发送 · Shift + Enter 换行
            {pendingAsk ? " · 先回答书友的问题，或者直接继续" : ""}
          </div>
        </div>
      </main>

      {selectedCitations && selectedCitations.length > 0 && (
        <CitationDrawer
          bookId={book.id}
          citations={selectedCitations}
          readerMode={!labMode}
          onClose={() => setSelectedCitations(null)}
        />
      )}

      {labMode && knowledgeOpen && (
        <Suspense fallback={null}>
          <KnowledgePanel
            bookId={book.id}
            onClose={() => setKnowledgeOpen(false)}
          />
        </Suspense>
      )}
    </div>
  );
}

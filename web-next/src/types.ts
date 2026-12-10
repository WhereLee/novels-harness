export type Health = {
  ok: boolean;
  model: string;
  provider?: string;
  api_key_configured?: boolean;
  web_built?: boolean;
  library: string;
  context?: ContextBudget;
  max_output_tokens?: number;
};

export type ContextBudget = {
  context_tokens: number;
  output_reserve_tokens: number;
  compact_at_tokens: number;
  keep_recent_tokens: number;
  tool_result_tokens: number;
  compaction_summary_tokens: number;
};

export type CompactionInfo = {
  ts?: string;
  before_tokens?: number;
  after_tokens?: number;
  covered_turns?: number;
  kept_messages?: number;
  dropped_messages?: number;
  summary?: string;
  summary_chars?: number;
  mode?: string;
  manual?: boolean;
};

export type ContextInfo = {
  tokens: number;
  raw_tokens?: number;
  calibration?: number;
  messages: number;
  system_chars?: number;
  turns: number;
  message_count: number;
  budget: ContextBudget;
  last_compaction: CompactionInfo | null;
};

export type KnowledgeOverview = {
  book_id: string;
  wiki: Record<string, number>;
  priors: Record<string, number>;
  probes: Record<string, number>;
  journal: number;
  active_prior: {
    id: string;
    content: string;
    confidence: string;
    updated_at: string;
  } | null;
  last_selection: {
    status?: string;
    approved?: boolean;
    winner_id?: string;
    reason?: string;
    selection_probes?: number;
    holdout_probes?: number;
    created_at?: string;
  } | null;
  last_eval: {
    status?: string;
    passed?: boolean;
    passed_count?: number;
    total?: number;
    pass_rate?: number;
    min_pass_rate?: number;
    previous_pass_rate?: number;
    delta?: number;
    created_at?: string;
  } | null;
};

export type KnowledgeWikiItem = {
  id: string;
  page: string;
  claim: string;
  status: string;
  confidence: string;
  version: number;
  sources: Array<{
    chapter: number;
    start: number;
    end: number;
    quote?: string;
  }>;
  updated_at: string;
};

export type KnowledgePriorItem = {
  id: string;
  content: string;
  status: string;
  confidence: string;
  version: number;
  evidence_ids: string[];
  updated_at: string;
};

export type KnowledgeProbeItem = {
  id: string;
  question: string;
  kind: string;
  expect: Record<string, unknown>;
  holdout: boolean;
  status: string;
  updated_at: string;
};

export type KnowledgeReports = {
  selection: Record<string, unknown> | null;
  eval: Record<string, unknown> | null;
};

export type CompactResult = {
  compacted: boolean;
  reason?: string;
  before_tokens: number;
  after_tokens: number;
  covered_turns?: number;
  kept_messages?: number;
  dropped_messages?: number;
  summary?: string;
  summary_chars?: number;
  mode?: string;
  created_at?: string;
  budget?: ContextBudget;
};

export type BookRecord = {
  id: string;
  title: string;
  author: string;
  status: "processing" | "profiling" | "ready" | "error";
  error: string;
  source_file: string;
  encoding: string;
  chapter_count: number;
  char_count: number;
  created_at: string;
  updated_at: string;
  profile_version: number;
  reader_version?: number;
};

export type CastMember = {
  name: string;
  role?: string;
  aliases?: string[];
};

export type BookProfile = {
  title: string;
  author: string;
  genre: string;
  narrative_style: string;
  cast: CastMember[];
  terms: string[];
  themes: string[];
  boundaries: string[];
  angles: string[];
  overlay: string;
  confidence: string;
  version: number;
  updated_at: string;
};

export type ChapterInfo = {
  seq: number;
  title: string;
  chars: number;
};

export type ReaderProfile = {
  reader_id: string;
  book_id: string;
  preferences: string[];
  boundaries: string[];
  angles: string[];
  notes: string[];
  reading_progress: string;
  open_questions: string[];
  version: number;
  updated_at: string;
};

export type BookDetail = {
  book: BookRecord;
  profile: BookProfile | null;
  reader_profile?: ReaderProfile | null;
  chapters: ChapterInfo[];
};

export type Ask = {
  question: string;
  options?: string[];
};

export type SessionMeta = {
  id: string;
  book_id: string;
  title: string;
  created_at: string;
  updated_at: string;
  pending_ask: Ask | null;
  message_count: number;
  answered_count?: number;
  active_turn_id?: string;
  active_question?: string;
  active_started_at?: string;
  active_status?: string;
};

export type ActiveTurn = {
  turn_id: string;
  question: string;
  status: string;
  status_text: string;
  text: string;
  reasoning: string;
  process: ProcessStep[];
  last_event_seq: number;
  elapsed_ms: number;
  started_at: string;
  interrupted?: boolean;
};

export type Citation = {
  chapter: number;
  title: string;
  line: number;
  end?: number;
  text: string;
  kind?: string;
  quote_hash?: string;
};

export type ProcessStep = {
  id: string;
  kind: string;
  label: string;
  detail?: string;
  status: "running" | "done" | "error";
  started_ms?: number;
  elapsed_ms?: number;
};

export type HarnessTranscriptMessage = {
  id: string;
  seq: number;
  role: "user" | "assistant" | "tool" | "system" | "developer";
  content: string;
  turn_id?: string;
  status?: string;
  citations?: Citation[];
  ask?: Ask | null;
  process?: ProcessStep[];
  reasoning?: string;
  elapsed_ms?: number;
  timings?: Record<string, number>;
  protocol?: string;
  observed_spans?: number;
  interrupted?: boolean;
  error?: string;
  stale_corpus?: boolean;
  tool_trace?: Array<Record<string, unknown>>;
};

export type HarnessActiveTurn = {
  turn_id: string;
  question: string;
  status: string;
  status_text: string;
  text: string;
  reasoning: string;
  process: ProcessStep[];
  elapsed_ms: number;
  last_event_seq: number;
  started_at: number;
};

export type HarnessSessionRow = {
  id: string;
  book_id: string;
  title: string;
  message_count: number;
  answered_count: number;
  active_turn_id: string;
  active_question: string;
  active_started_at: number;
  pending_ask: Ask | null;
  status: string;
  updated_at: number;
};

export type SessionProjectionView = {
  session: {
    id: string;
    created_at: number;
    book_id: string;
    title: string;
  };
  seq: number;
  book: BookRecord;
  projections: {
    transcript: { messages: HarnessTranscriptMessage[] };
    sessionList: HarnessSessionRow;
    activeTurn: HarnessActiveTurn | null;
    latestTurn: HarnessActiveTurn | null;
    pendingAsk: Ask | null;
  };
};

export type ChatMessage = {
  id?: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  ask?: Ask | null;
  status?: string;
  error?: boolean;
  errorDetail?: string;
  staleCorpus?: boolean;
  observedSpans?: number;
  process?: ProcessStep[];
  reasoning?: string;
  elapsedMs?: number;
  timings?: Record<string, number>;
  protocol?: string;
  turnId?: string;
};

export type DonePayload = {
  answer: string;
  status: string;
  elapsed_ms: number;
  usage: Record<string, number>;
  ask: Ask | null;
  citations: Citation[];
  observed_spans?: number;
  process?: ProcessStep[];
  reasoning?: string;
  timings?: Record<string, number>;
  protocol?: string;
  profile_version?: number;
  fallback_reason?: string;
  turn_id?: string;
};

export type StatusPayload = {
  message: string;
  event?: string;
  tool?: string;
};

export type CancelledPayload = {
  process?: ProcessStep[];
  reasoning?: string;
};

export type ErrorPayload = {
  message: string;
  detail?: string;
  process?: ProcessStep[];
  reasoning?: string;
  usage?: Record<string, number>;
  request_id?: string;
  kind?: string;
};

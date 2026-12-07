export type Health = {
  ok: boolean;
  model: string;
  provider?: string;
  api_key_configured?: boolean;
  web_built?: boolean;
  library: string;
};

export type BookProgress = {
  phase?: string;
  message?: string;
  detail?: string;
  completed?: number;
  total?: number;
  failed?: number;
  elapsed_ms?: number;
  started_at?: string;
  heartbeat_at?: string;
};

export type BookRecord = {
  id: string;
  title: string;
  author: string;
  status: "processing" | "deep_reading" | "profiling" | "ready" | "error";
  error: string;
  source_file: string;
  encoding: string;
  chapter_count: number;
  char_count: number;
  created_at: string;
  updated_at: string;
  profile_version: number;
  progress?: BookProgress;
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

export type BookDetail = {
  book: BookRecord;
  profile: BookProfile | null;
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
};

export type Citation = {
  chapter: number;
  title: string;
  line: number;
  text: string;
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

export type ChatMessage = {
  id?: string;
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  ask?: Ask | null;
  status?: string;
  error?: boolean;
  process?: ProcessStep[];
  reasoning?: string;
  elapsedMs?: number;
  timings?: Record<string, number>;
  protocol?: string;
};

export type DonePayload = {
  answer: string;
  status: string;
  elapsed_ms: number;
  usage: Record<string, number>;
  ask: Ask | null;
  citations: Citation[];
  process?: ProcessStep[];
  reasoning?: string;
  timings?: Record<string, number>;
  protocol?: string;
  profile_version?: number;
  fallback_reason?: string;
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
};

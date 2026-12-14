/**
 * Wire types and validation for the V1-06 harness projection contract.
 * The client never folds domain state; it only stores whole Host values.
 */

export const BASE_PROJECTION_KEYS = [
  "transcript",
  "sessionList",
  "activeTurn",
  "latestTurn",
  "pendingAsk",
] as const;

export const EXTENSION_PROJECTION_KEYS = [
  "subagentCatalog",
  "subagentRun",
  "jobCatalog",
] as const;

export const PROJECTION_KEYS = [
  ...BASE_PROJECTION_KEYS,
  ...EXTENSION_PROJECTION_KEYS,
] as const;

export type ProjectionKey = (typeof PROJECTION_KEYS)[number];

export const ERROR_CODES = [
  "ACCESS_DENIED",
  "NOT_FOUND",
  "PROTOCOL_ERROR",
  "SEQ_GAP",
  "STALE_CURSOR",
  "STALE_GENERATION",
] as const;

export type ErrorCode = (typeof ERROR_CODES)[number];

export class ProtocolViolation extends Error {
  readonly code = "PROTOCOL_ERROR" as const;

  constructor(message: string) {
    super(message);
    this.name = "ProtocolViolation";
  }
}

export type TextBlock = { type: "text"; text: string };
export type ReasoningBlock = { type: "reasoning"; text: string };
export type ToolCallBlock = {
  type: "tool-call";
  id: string;
  name: string;
  arguments: string;
};
export type ContentBlock = TextBlock | ReasoningBlock | ToolCallBlock;

export type TranscriptMessage = {
  role: string;
  id?: string;
  content: ContentBlock[];
  source?: Record<string, unknown>;
  toolCallId?: string;
  isError?: boolean;
  [key: string]: unknown;
};

export type TranscriptEntry = {
  seq: number;
  turn?: number;
  type: string;
  message: TranscriptMessage;
  turnStatus?: string;
  callView?: unknown;
  resultView?: unknown;
};

export type TranscriptView = { messages: TranscriptEntry[] };

export type SessionListView = {
  id: string;
  title: string;
  user_message_count: number;
  assistant_message_count: number;
  tool_result_count: number;
  message_count: number;
  active_turn: number;
  status: string;
  updated_at: number;
};

export type TurnView = {
  turn: number;
  turn_id: string;
  status: string;
  started_at: number;
  ended_at?: number;
  last_event_seq: number;
  step: number;
  text: string;
  reasoning: string;
  interrupted?: boolean;
  reason?: Record<string, unknown>;
};

export type PendingAskView = { question: string; options?: string[] };

export type SubagentCatalogEntry = {
  childId: string;
  name: string;
  label: string;
  mode: string;
  createdAt: number;
};

export type SubagentCatalogView = { children: SubagentCatalogEntry[] };

export type JobCatalogEntry = {
  jobId: string;
  kind: string;
  label: string;
  startedAt: number;
  status: string;
  finishedAt?: number | null;
  cause?: string | null;
  detail?: string | null;
  producerReported?: boolean | null;
};

export type JobCatalogView = { jobs: JobCatalogEntry[] };

export type SubagentRunView = {
  name: string | null;
  runId: string | null;
  status: string;
  provider: string | null;
  parentSessionId: string | null;
  startedAt: number | null;
  endedAt: number | null;
  stopReason: string | null;
  lastAssistantMessage: ContentBlock[] | null;
  diagnostic: string | null;
  interrupted: boolean;
};

export type ProjectionViewMap = {
  transcript: TranscriptView;
  sessionList: SessionListView;
  activeTurn: TurnView | null;
  latestTurn: TurnView | null;
  pendingAsk: PendingAskView | null;
  subagentCatalog: SubagentCatalogView;
  subagentRun: SubagentRunView;
  jobCatalog: JobCatalogView;
};

export type ProjectionEntry<K extends ProjectionKey = ProjectionKey> = {
  key: K;
  stateVersion: number;
  viewSchema: string;
  value: ProjectionViewMap[K];
};

export type Snapshot = {
  contractVersion: number;
  sessionId: string;
  seq: number;
  header: Record<string, unknown>;
  projections: Partial<Record<ProjectionKey, ProjectionEntry>>;
};

export type Patch = {
  key: ProjectionKey;
  stateVersion: number;
  viewSchema: string;
  value: unknown;
};

export type OpenFrame = {
  type: "open";
  streamId: string;
  generation: number;
  seq: number;
  snapshot: Snapshot;
};

export type ItemFrame = {
  type: "item";
  streamId: string;
  generation: number;
  seq: number;
  patches: Patch[];
  repair?: boolean;
};

export type EndFrame = {
  type: "end";
  streamId: string;
  generation: number;
  reason: string;
};

export type ServerErrorFrame = {
  type: "error";
  streamId: string;
  generation: number;
  error: { code: ErrorCode; message: string; details?: unknown };
};

export type ServerFrame = OpenFrame | ItemFrame | EndFrame | ServerErrorFrame;

export type ClientFrame =
  | { type: "open"; streamId: string; sessionId: string; afterSeq?: number; keys?: ProjectionKey[] }
  | { type: "accept"; streamId: string; generation: number; seq: number }
  | { type: "cancel"; streamId: string };

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function requireRecord(value: unknown, name: string): Record<string, unknown> {
  if (!isRecord(value)) throw new ProtocolViolation(`${name} must be an object`);
  return value;
}

function requireString(value: unknown, name: string): string {
  if (typeof value !== "string" || value.length === 0) {
    throw new ProtocolViolation(`${name} must be a non-empty string`);
  }
  return value;
}

function requireInt(value: unknown, name: string, minimum = 0): number {
  if (typeof value !== "number" || !Number.isInteger(value) || value < minimum) {
    throw new ProtocolViolation(`${name} must be an integer >= ${minimum}`);
  }
  return value;
}

function isProjectionKey(value: unknown): value is ProjectionKey {
  return (
    typeof value === "string" &&
    (PROJECTION_KEYS as readonly string[]).includes(value)
  );
}

function decodePatch(raw: unknown): Patch {
  const patch = requireRecord(raw, "patch");
  if (!isProjectionKey(patch.key)) {
    throw new ProtocolViolation("patch key is outside the contract");
  }
  if (!("value" in patch)) {
    throw new ProtocolViolation("patch is missing its value");
  }
  return {
    key: patch.key,
    stateVersion:
      typeof patch.stateVersion === "number" ? patch.stateVersion : 0,
    viewSchema: typeof patch.viewSchema === "string" ? patch.viewSchema : "",
    value: patch.value,
  };
}

export function validateSnapshot(raw: unknown): Snapshot {
  const snapshot = requireRecord(raw, "open.snapshot");
  const seq = requireInt(snapshot.seq, "snapshot.seq");
  const sessionId = requireString(snapshot.sessionId, "snapshot.sessionId");
  const projections = requireRecord(snapshot.projections, "snapshot.projections");
  for (const [key, entry] of Object.entries(projections)) {
    if (!isProjectionKey(key)) {
      throw new ProtocolViolation(`snapshot projection key ${key} is outside the contract`);
    }
    if (!isRecord(entry)) {
      throw new ProtocolViolation(`snapshot projection ${key} must be an object`);
    }
    if (!("value" in entry)) {
      throw new ProtocolViolation(`snapshot projection ${key} is missing its value`);
    }
  }
  return {
    contractVersion:
      typeof snapshot.contractVersion === "number" ? snapshot.contractVersion : 0,
    sessionId,
    seq,
    header: isRecord(snapshot.header) ? snapshot.header : {},
    projections: projections as Snapshot["projections"],
  };
}

export function decodeServerFrame(raw: unknown): ServerFrame {
  const frame = requireRecord(raw, "frame");
  const kind = requireString(frame.type, "frame.type");
  if (kind === "open") {
    return {
      type: "open",
      streamId: requireString(frame.streamId, "streamId"),
      generation: requireInt(frame.generation, "generation"),
      seq: requireInt(frame.seq, "seq"),
      snapshot: validateSnapshot(frame.snapshot),
    };
  }
  if (kind === "item") {
    const patches = frame.patches;
    if (!Array.isArray(patches)) {
      throw new ProtocolViolation("item.patches must be an array");
    }
    return {
      type: "item",
      streamId: requireString(frame.streamId, "streamId"),
      generation: requireInt(frame.generation, "generation"),
      seq: requireInt(frame.seq, "seq"),
      patches: patches.map(decodePatch),
      ...("repair" in frame ? { repair: Boolean(frame.repair) } : {}),
    };
  }
  if (kind === "end") {
    return {
      type: "end",
      streamId: requireString(frame.streamId, "streamId"),
      generation: requireInt(frame.generation, "generation"),
      reason:
        typeof frame.reason === "string" && frame.reason
          ? frame.reason
          : "ended",
    };
  }
  if (kind === "error") {
    const error = requireRecord(frame.error, "error.error");
    const code = error.code;
    if (
      typeof code !== "string" ||
      !(ERROR_CODES as readonly string[]).includes(code)
    ) {
      throw new ProtocolViolation(`unknown error code: ${String(code)}`);
    }
    // Connection-level errors carry no stream and may arrive before any
    // generation exists. streamId and generation therefore default the same
    // way ("" / 0) when the server omits them; present-but-invalid values are
    // still rejected. The wire shape itself is unchanged.
    let streamId = "";
    if (frame.streamId !== undefined && frame.streamId !== null) {
      if (typeof frame.streamId !== "string") {
        throw new ProtocolViolation("error.streamId must be a string");
      }
      streamId = frame.streamId;
    }
    let generation = 0;
    if (frame.generation !== undefined && frame.generation !== null) {
      generation = requireInt(frame.generation, "generation");
    }
    return {
      type: "error",
      streamId,
      generation,
      error: {
        code: code as ErrorCode,
        message: typeof error.message === "string" ? error.message : "",
        ...("details" in error ? { details: error.details } : {}),
      },
    };
  }
  throw new ProtocolViolation(`unknown server frame: ${kind}`);
}

export function encodeClientFrame(frame: ClientFrame): string {
  return JSON.stringify(frame);
}

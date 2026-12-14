import type {
  BookDetail,
  BookRecord,
  Citation,
  Health,
  KnowledgeOverview,
  KnowledgePriorItem,
  KnowledgeProbeItem,
  KnowledgeReports,
  KnowledgeWikiItem,
} from "./types";
import { ApiError, isAbortError } from "./lib/errors";

export const DEFAULT_TIMEOUT_MS = 20_000;
const UPLOAD_TIMEOUT_MS = 120_000;

export type RequestOptions = {
  /** Caller cancellation (unmount, superseded request). */
  signal?: AbortSignal;
  timeoutMs?: number;
};

async function errorDetail(response: Response): Promise<string> {
  let detail = response.statusText;
  try {
    const data = (await response.json()) as { detail?: unknown };
    if (data && typeof data.detail === "string" && data.detail) {
      detail = data.detail;
    }
  } catch {
    // keep the status text
  }
  return detail || `请求失败（${response.status}）`;
}

async function readJson<T>(response: Response): Promise<T> {
  if (response.status === 401) {
    throw new ApiError("登录状态已失效，请重新登录。", 401, "UNAUTHORIZED");
  }
  if (!response.ok) {
    throw new ApiError(
      await errorDetail(response),
      response.status,
      `HTTP_${response.status}`,
    );
  }
  return response.json() as Promise<T>;
}

function abortReason(signal: AbortSignal): unknown {
  return isAbortError(signal.reason)
    ? signal.reason
    : Object.assign(new Error("The operation was aborted."), {
        name: "AbortError",
      });
}

/**
 * Reject as soon as the signal aborts, even if a body read ignores the
 * signal (real fetch aborts the body stream, but mocks may hang forever).
 */
function readWithAbort<T>(promise: Promise<T>, signal: AbortSignal): Promise<T> {
  return new Promise<T>((resolve, reject) => {
    const onAbort = () => reject(abortReason(signal));
    if (signal.aborted) onAbort();
    else signal.addEventListener("abort", onAbort, { once: true });
    promise.then(
      (value) => {
        signal.removeEventListener("abort", onAbort);
        resolve(value);
      },
      (error: unknown) => {
        signal.removeEventListener("abort", onAbort);
        reject(error);
      },
    );
  });
}

/**
 * Single entry point for JSON API calls: every request gets an AbortSignal,
 * a timeout, and explicit 401/HTTP/network errors. A caller abort (superseded
 * or unmounted) is rethrown as-is so callers can ignore it; a timeout or
 * network failure becomes an ApiError with a stable code.
 */
export async function requestJson<T>(
  path: string,
  init: RequestInit = {},
  options: RequestOptions = {},
): Promise<T> {
  const timeoutMs = options.timeoutMs ?? DEFAULT_TIMEOUT_MS;
  const controller = new AbortController();
  const external = options.signal;
  const onAbort = () => controller.abort();
  if (external) {
    if (external.aborted) controller.abort();
    else external.addEventListener("abort", onAbort, { once: true });
  }
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  try {
    let response: Response;
    try {
      response = await fetch(path, { ...init, signal: controller.signal });
    } catch (error) {
      if (timedOut) {
        throw new ApiError("请求超时了，再试一次。", 0, "TIMEOUT");
      }
      if (external?.aborted) throw error;
      throw new ApiError("网络连接失败了，再试一次。", 0, "NETWORK");
    }
    try {
      return await readWithAbort(readJson<T>(response), controller.signal);
    } catch (error) {
      if (timedOut) {
        throw new ApiError("请求超时了，再试一次。", 0, "TIMEOUT");
      }
      throw error;
    }
  } finally {
    clearTimeout(timer);
    external?.removeEventListener("abort", onAbort);
  }
}

export async function getHealth(signal?: AbortSignal): Promise<Health> {
  return requestJson<Health>("/api/health", {}, { signal });
}

export async function listBooks(signal?: AbortSignal): Promise<BookRecord[]> {
  return requestJson<BookRecord[]>("/api/books", {}, { signal });
}

export async function getBook(
  bookId: string,
  signal?: AbortSignal,
): Promise<BookDetail> {
  return requestJson<BookDetail>(`/api/books/${bookId}`, {}, { signal });
}

export async function uploadBook(
  file: File,
  title: string,
  author: string,
): Promise<BookRecord> {
  const form = new FormData();
  form.append("file", file);
  form.append("title", title);
  form.append("author", author);
  return requestJson<BookRecord>(
    "/api/books",
    { method: "POST", body: form },
    { timeoutMs: UPLOAD_TIMEOUT_MS },
  );
}

export async function getKnowledgeOverview(
  bookId: string,
  signal?: AbortSignal,
): Promise<KnowledgeOverview> {
  return requestJson<KnowledgeOverview>(
    `/api/books/${bookId}/knowledge/overview`,
    {},
    { signal },
  );
}

export async function getKnowledgeWiki(
  bookId: string,
  query = "",
  status?: string,
  signal?: AbortSignal,
): Promise<KnowledgeWikiItem[]> {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (status) params.set("status", status);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return requestJson<KnowledgeWikiItem[]>(
    `/api/books/${bookId}/knowledge/wiki${suffix}`,
    {},
    { signal },
  );
}

export async function getKnowledgePriors(
  bookId: string,
  status?: string,
  signal?: AbortSignal,
): Promise<KnowledgePriorItem[]> {
  const suffix = status ? `?status=${encodeURIComponent(status)}` : "";
  return requestJson<KnowledgePriorItem[]>(
    `/api/books/${bookId}/knowledge/priors${suffix}`,
    {},
    { signal },
  );
}

export async function getKnowledgeProbes(
  bookId: string,
  signal?: AbortSignal,
): Promise<KnowledgeProbeItem[]> {
  return requestJson<KnowledgeProbeItem[]>(
    `/api/books/${bookId}/knowledge/probes`,
    {},
    { signal },
  );
}

export async function getKnowledgeReports(
  bookId: string,
  signal?: AbortSignal,
): Promise<KnowledgeReports> {
  return requestJson<KnowledgeReports>(
    `/api/books/${bookId}/knowledge/reports`,
    {},
    { signal },
  );
}

export async function promoteWiki(
  bookId: string,
  entryId: string,
): Promise<KnowledgeWikiItem> {
  return requestJson<KnowledgeWikiItem>(
    `/api/books/${bookId}/knowledge/wiki/${encodeURIComponent(entryId)}/promote`,
    { method: "POST" },
  );
}

export async function archiveWiki(
  bookId: string,
  entryId: string,
): Promise<KnowledgeWikiItem> {
  return requestJson<KnowledgeWikiItem>(
    `/api/books/${bookId}/knowledge/wiki/${encodeURIComponent(entryId)}/archive`,
    {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "手动归档" }),
    },
  );
}

export interface KnowledgeJob {
  job_id: string;
  book_id?: string;
  kind: string;
  status: "running" | "succeeded" | "failed";
  result: Record<string, unknown> | null;
  error: string;
  created_at: string;
  finished_at: string;
}

async function postKnowledgeJob(
  path: string,
  body: unknown,
): Promise<KnowledgeJob> {
  return requestJson<KnowledgeJob>(`${path}?async=1`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function consolidateKnowledgeAsync(
  bookId: string,
  maxEntries = 12,
): Promise<KnowledgeJob> {
  return postKnowledgeJob(`/api/books/${bookId}/knowledge/consolidate`, {
    max_entries: maxEntries,
  });
}

export async function buildBookMapAsync(
  bookId: string,
  maxChapters = 24,
): Promise<KnowledgeJob> {
  return postKnowledgeJob(`/api/books/${bookId}/book-map/build`, {
    max_chapters: maxChapters,
  });
}

export async function selectPriorAsync(
  bookId: string,
  maxCandidates = 3,
): Promise<KnowledgeJob> {
  return postKnowledgeJob(`/api/books/${bookId}/knowledge/select-prior`, {
    max_candidates: maxCandidates,
  });
}

export async function runKnowledgeEvalAsync(
  bookId: string,
  minPassRate = 0.8,
): Promise<KnowledgeJob> {
  return postKnowledgeJob(`/api/books/${bookId}/knowledge/eval`, {
    min_pass_rate: minPassRate,
  });
}

export async function getKnowledgeJob(
  bookId: string,
  jobId: string,
  signal?: AbortSignal,
): Promise<KnowledgeJob> {
  return requestJson<KnowledgeJob>(
    `/api/books/${bookId}/knowledge/jobs/${encodeURIComponent(jobId)}`,
    {},
    { signal },
  );
}

export async function readChapter(
  bookId: string,
  seq: number,
  line: number,
  lineEnd?: number,
  context = 3,
  signal?: AbortSignal,
): Promise<{ text: string; title: string }> {
  const start = Math.max(1, line - context);
  const end = Math.max(line + context, (lineEnd ?? line) + context);
  return requestJson<{ text: string; title: string }>(
    `/api/books/${bookId}/chapters/${seq}?start=${start}&end=${end}`,
    {},
    { signal },
  );
}

export function citationKey(citation: Citation): string {
  return `${citation.chapter}:${citation.line}:${citation.text.slice(0, 24)}`;
}

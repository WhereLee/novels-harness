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

async function readJson<T>(response: Response): Promise<T> {
  if (!response.ok) {
    let detail = response.statusText;
    try {
      const data = await response.json();
      detail = data.detail || detail;
    } catch {
      // keep status text
    }
    throw new Error(detail);
  }
  return response.json() as Promise<T>;
}

export async function getHealth(): Promise<Health> {
  return readJson<Health>(await fetch("/api/health"));
}

export async function listBooks(): Promise<BookRecord[]> {
  return readJson<BookRecord[]>(await fetch("/api/books"));
}

export async function getBook(bookId: string): Promise<BookDetail> {
  return readJson<BookDetail>(await fetch(`/api/books/${bookId}`));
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
  return readJson<BookRecord>(
    await fetch("/api/books", { method: "POST", body: form }),
  );
}

export async function getKnowledgeOverview(
  bookId: string,
): Promise<KnowledgeOverview> {
  return readJson<KnowledgeOverview>(
    await fetch(`/api/books/${bookId}/knowledge/overview`),
  );
}

export async function getKnowledgeWiki(
  bookId: string,
  query = "",
  status?: string,
): Promise<KnowledgeWikiItem[]> {
  const params = new URLSearchParams();
  if (query) params.set("q", query);
  if (status) params.set("status", status);
  const suffix = params.toString() ? `?${params.toString()}` : "";
  return readJson<KnowledgeWikiItem[]>(
    await fetch(`/api/books/${bookId}/knowledge/wiki${suffix}`),
  );
}

export async function getKnowledgePriors(
  bookId: string,
  status?: string,
): Promise<KnowledgePriorItem[]> {
  const suffix = status ? `?status=${encodeURIComponent(status)}` : "";
  return readJson<KnowledgePriorItem[]>(
    await fetch(`/api/books/${bookId}/knowledge/priors${suffix}`),
  );
}

export async function getKnowledgeProbes(
  bookId: string,
): Promise<KnowledgeProbeItem[]> {
  return readJson<KnowledgeProbeItem[]>(
    await fetch(`/api/books/${bookId}/knowledge/probes`),
  );
}

export async function getKnowledgeReports(
  bookId: string,
): Promise<KnowledgeReports> {
  return readJson<KnowledgeReports>(
    await fetch(`/api/books/${bookId}/knowledge/reports`),
  );
}

export async function promoteWiki(
  bookId: string,
  entryId: string,
): Promise<KnowledgeWikiItem> {
  return readJson<KnowledgeWikiItem>(
    await fetch(
      `/api/books/${bookId}/knowledge/wiki/${encodeURIComponent(entryId)}/promote`,
      { method: "POST" },
    ),
  );
}

export async function archiveWiki(
  bookId: string,
  entryId: string,
): Promise<KnowledgeWikiItem> {
  return readJson<KnowledgeWikiItem>(
    await fetch(
      `/api/books/${bookId}/knowledge/wiki/${encodeURIComponent(entryId)}/archive`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ reason: "手动归档" }),
      },
    ),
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
  return readJson<KnowledgeJob>(
    await fetch(`${path}?async=1`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    }),
  );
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
): Promise<KnowledgeJob> {
  return readJson<KnowledgeJob>(
    await fetch(
      `/api/books/${bookId}/knowledge/jobs/${encodeURIComponent(jobId)}`,
    ),
  );
}

export async function readChapter(
  bookId: string,
  seq: number,
  line: number,
  lineEnd?: number,
  context = 3,
): Promise<{ text: string; title: string }> {
  const start = Math.max(1, line - context);
  const end = Math.max(line + context, (lineEnd ?? line) + context);
  return readJson<{ text: string; title: string }>(
    await fetch(
      `/api/books/${bookId}/chapters/${seq}?start=${start}&end=${end}`,
    ),
  );
}

export function citationKey(citation: Citation): string {
  return `${citation.chapter}:${citation.line}:${citation.text.slice(0, 24)}`;
}

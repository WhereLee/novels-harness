export type JobRow = {
  id: string;
  kind: string;
  label: string;
  status: string;
  startedAt: number;
  source: "live" | "durable";
  progress?: string;
  detail?: string;
  exitCode?: number;
  finishedAt?: number;
  cause?: string;
  producerReported?: boolean;
  output?: { total: number; earliest: number; spillPaths?: string[] };
};

export type JobChunk = {
  at: number;
  text: string;
  channel?: string;
  gapBefore?: true;
};

export type JobList = { jobs: JobRow[] };

export type JobOutput = {
  job: JobRow;
  chunks: JobChunk[];
  next: number;
  lossy: boolean;
};

export type JobKill = {
  outcome: "requested" | "already-finished";
  job: JobRow | null;
};

export class JobsApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "JobsApiError";
    this.code = code;
  }
}

function base(sessionId: string, jobId?: string): string {
  const root = `/api/harness/sessions/${encodeURIComponent(sessionId)}/jobs`;
  return jobId === undefined ? root : `${root}/${encodeURIComponent(jobId)}`;
}

async function failure(response: Response): Promise<JobsApiError> {
  let code = "HTTP_" + String(response.status);
  let message = response.statusText || "请求失败了。";
  try {
    const body = (await response.json()) as {
      error?: { code?: string; message?: string };
      detail?: string;
    };
    if (body.error?.code) code = body.error.code;
    if (body.error?.message) message = body.error.message;
    else if (body.detail) message = body.detail;
  } catch {
    // keep status text
  }
  return new JobsApiError(code, message);
}

export async function fetchJobs(
  sessionId: string,
  fetchImpl: typeof fetch = fetch,
): Promise<JobList> {
  const response = await fetchImpl(base(sessionId));
  if (!response.ok) throw await failure(response);
  return (await response.json()) as JobList;
}

export async function fetchJobOutput(
  sessionId: string,
  jobId: string,
  from = 0,
  fetchImpl: typeof fetch = fetch,
): Promise<JobOutput> {
  const response = await fetchImpl(`${base(sessionId, jobId)}/output?from=${from}`);
  if (!response.ok) throw await failure(response);
  return (await response.json()) as JobOutput;
}

export async function killJob(
  sessionId: string,
  jobId: string,
  fetchImpl: typeof fetch = fetch,
): Promise<JobKill> {
  const response = await fetchImpl(`${base(sessionId, jobId)}/kill`, {
    method: "POST",
  });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as JobKill;
}

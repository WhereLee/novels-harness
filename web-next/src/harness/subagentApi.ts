export type SubagentAgent = {
  name: string;
  path: string | null;
  childId: string;
  label: string;
  status: "running" | "inactive";
  activationStatus: "live" | "settled" | "orphaned";
  stopReason: string | null;
};

export type SubagentList = {
  running: number;
  limit: number;
  agents: SubagentAgent[];
  diagnostics: Array<{ id: string; reason: string }>;
};

export class SubagentApiError extends Error {
  readonly code: string;

  constructor(code: string, message: string) {
    super(message);
    this.name = "SubagentApiError";
    this.code = code;
  }
}

function base(sessionId: string): string {
  return `/api/harness/sessions/${encodeURIComponent(sessionId)}/subagents`;
}

async function failure(response: Response): Promise<SubagentApiError> {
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
  return new SubagentApiError(code, message);
}

export async function fetchSubagents(
  sessionId: string,
  fetchImpl: typeof fetch = fetch,
): Promise<SubagentList> {
  const response = await fetchImpl(base(sessionId));
  if (!response.ok) throw await failure(response);
  return (await response.json()) as SubagentList;
}

export async function sendSubagentMessage(
  sessionId: string,
  agent: string,
  message: string,
  delivery: "steer" | "queue" = "steer",
  fetchImpl: typeof fetch = fetch,
): Promise<{ messageId: string }> {
  const response = await fetchImpl(base(sessionId) + "/prompt", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ agent, message, delivery }),
  });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as { messageId: string };
}

export async function interruptSubagent(
  sessionId: string,
  agent: string,
  fetchImpl: typeof fetch = fetch,
): Promise<{ accepted: boolean }> {
  const response = await fetchImpl(base(sessionId) + "/interrupt", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ agent }),
  });
  if (!response.ok) throw await failure(response);
  return (await response.json()) as { accepted: boolean };
}

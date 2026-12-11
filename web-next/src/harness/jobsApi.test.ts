import { describe, expect, it } from "vitest";
import {
  fetchJobOutput,
  fetchJobs,
  JobsApiError,
  killJob,
  type JobRow,
} from "./jobsApi";

function fakeResponse(body: unknown, status = 200): Response {
  return {
    ok: status >= 200 && status < 300,
    status,
    statusText: status === 200 ? "OK" : "ERROR",
    json: async () => body,
  } as unknown as Response;
}

const row: JobRow = {
  id: "stats-1",
  kind: "stats",
  label: "count chapter 3",
  status: "running",
  startedAt: 1,
  source: "live",
  output: { total: 10, earliest: 0 },
};

describe("jobs api", () => {
  it("fetches the roster and encodes the session", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl = (async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      return fakeResponse({ jobs: [row] });
    }) as typeof fetch;
    const list = await fetchJobs("s/1", fetchImpl);
    expect(calls[0].url).toBe("/api/harness/sessions/s%2F1/jobs");
    expect(list.jobs[0]).toMatchObject({ id: "stats-1", status: "running" });
  });

  it("reads output from an offset", async () => {
    const calls: string[] = [];
    const fetchImpl = (async (url: string) => {
      calls.push(String(url));
      return fakeResponse({
        job: row,
        chunks: [{ at: 10, text: "abc" }],
        next: 13,
        lossy: false,
      });
    }) as typeof fetch;
    const output = await fetchJobOutput("s1", "stats-1", 10, fetchImpl);
    expect(calls[0]).toBe(
      "/api/harness/sessions/s1/jobs/stats-1/output?from=10",
    );
    expect(output.next).toBe(13);
    expect(output.chunks[0]).toMatchObject({ at: 10, text: "abc" });
  });

  it("posts the human kill", async () => {
    const calls: Array<{ url: string; init?: RequestInit }> = [];
    const fetchImpl = (async (url: string, init?: RequestInit) => {
      calls.push({ url: String(url), init });
      return fakeResponse({ outcome: "requested", job: row });
    }) as typeof fetch;
    const killed = await killJob("s1", "stats-1", fetchImpl);
    expect(calls[0].url).toBe("/api/harness/sessions/s1/jobs/stats-1/kill");
    expect(calls[0].init?.method).toBe("POST");
    expect(killed.outcome).toBe("requested");
  });

  it("maps structured errors to the api error", async () => {
    const fetchImpl = (async () =>
      fakeResponse(
        { error: { code: "JOB_NOT_FOUND", message: "unknown job ghost" } },
        404,
      )) as typeof fetch;
    await expect(fetchJobs("s1", fetchImpl)).rejects.toMatchObject({
      name: "JobsApiError",
      code: "JOB_NOT_FOUND",
      message: "unknown job ghost",
    });
    await expect(fetchJobs("s1", fetchImpl)).rejects.toBeInstanceOf(
      JobsApiError,
    );
  });
});

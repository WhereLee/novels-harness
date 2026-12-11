import { useEffect, useMemo, useRef, useState } from "react";
import type { JobCatalogEntry } from "../../harness/contract";
import {
  fetchJobOutput,
  fetchJobs,
  killJob,
  type JobList,
  type JobOutput,
  type JobRow,
} from "../../harness/jobsApi";
import {
  jobCatalogSignature,
  jobRowKillable,
  jobRowObservable,
  mergeJobRows,
} from "../../harness/views";

const FOLD_LIMIT = 5;
const KILL_ARM_MS = 3_000;

const STATUS_LABEL: Record<string, string> = {
  running: "运行中",
  stopping: "停止中",
  completed: "已完成",
  killed: "已取消",
  failed: "失败",
};

type Filter = "all" | "live" | "settled";

function isLive(row: JobRow): boolean {
  return row.status === "running" || row.status === "stopping";
}

function message(error: unknown): string {
  return error instanceof Error ? error.message : "请求失败了。";
}

function statusText(row: JobRow): string {
  return STATUS_LABEL[row.status] ?? row.status;
}

export function JobsPanel({
  sessionId,
  cursor,
  entries,
}: {
  sessionId: string;
  cursor: number;
  entries: JobCatalogEntry[];
}) {
  const [list, setList] = useState<JobList | null>(null);
  const [filter, setFilter] = useState<Filter>("all");
  const [expanded, setExpanded] = useState<string | null>(null);
  const [settledOpen, setSettledOpen] = useState(false);
  const [armed, setArmed] = useState<string | null>(null);
  const [note, setNote] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const signature = jobCatalogSignature(entries);
  const seenCursor = useRef(cursor);
  const requestId = useRef(0);

  const refresh = () => {
    const current = ++requestId.current;
    fetchJobs(sessionId)
      .then((value) => {
        if (current !== requestId.current) return;
        setList(value);
        setError(null);
      })
      .catch((reason: unknown) => {
        if (current !== requestId.current) return;
        setError(message(reason));
      });
  };

  useEffect(() => {
    let live = true;
    const current = ++requestId.current;
    fetchJobs(sessionId)
      .then((value) => {
        if (live && current === requestId.current) setList(value);
      })
      .catch((reason: unknown) => {
        if (live && current === requestId.current) setError(message(reason));
      });
    return () => {
      live = false;
    };
  }, [sessionId, signature]);

  useEffect(() => {
    if (seenCursor.current === cursor) return;
    seenCursor.current = cursor;
    if (entries.length === 0) return;
    const timer = setTimeout(refresh, 120);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cursor, sessionId]);

  useEffect(() => {
    if (armed === null) return;
    const timer = setTimeout(() => setArmed(null), KILL_ARM_MS);
    return () => clearTimeout(timer);
  }, [armed]);

  const rows = useMemo(() => mergeJobRows(entries, list), [entries, list]);
  const liveRows = rows.filter(isLive);
  const settledRows = rows.filter((row) => !isLive(row));
  const shownSettled = settledOpen
    ? settledRows
    : settledRows.slice(0, FOLD_LIMIT);
  const visible =
    filter === "live"
      ? liveRows
      : filter === "settled"
        ? settledRows
        : [...liveRows, ...shownSettled];

  const askKill = (row: JobRow) => {
    if (armed !== row.id) {
      setArmed(row.id);
      setNote(null);
      return;
    }
    setArmed(null);
    killJob(sessionId, row.id)
      .then((result) => {
        setNote(
          result.outcome === "requested"
            ? `已请求取消 ${row.id}`
            : `${row.id} 已结束`,
        );
        refresh();
      })
      .catch((reason: unknown) => setNote(message(reason)));
  };

  return (
    <aside
      className="harness-jobs"
      data-testid="job-panel"
      data-job-count={rows.length}
      data-job-live={liveRows.length}
    >
      <header className="harness-subagent-head">
        <span className="harness-kicker">后台任务</span>
        <span className="harness-meta">
          {rows.length}
          {liveRows.length > 0 ? ` · 进行中 ${liveRows.length}` : ""}
        </span>
        <button type="button" className="ghost-button" onClick={refresh}>
          刷新
        </button>
      </header>
      <div className="harness-job-filters" role="group" aria-label="任务过滤">
        {(
          [
            ["all", "全部"],
            ["live", "进行中"],
            ["settled", "已结束"],
          ] as Array<[Filter, string]>
        ).map(([value, label]) => (
          <button
            key={value}
            type="button"
            className={`ghost-button${filter === value ? " harness-job-filter-active" : ""}`}
            data-filter={value}
            aria-pressed={filter === value}
            onClick={() => setFilter(value)}
          >
            {label}
          </button>
        ))}
      </div>
      {error && (
        <div className="harness-banner" role="alert">
          {error}
        </div>
      )}
      {note && (
        <div className="harness-banner" role="status">
          {note}
        </div>
      )}
      <ul className="harness-job-list">
        {visible.map((row) => {
          const observable = jobRowObservable(row);
          return (
            <li key={row.id} data-job-id={row.id} data-job-status={row.status}>
              <div className="harness-job-row">
                <button
                  type="button"
                  className={`harness-job-main${expanded === row.id ? " harness-job-row-active" : ""}`}
                  aria-pressed={expanded === row.id}
                  data-source={row.source}
                  onClick={() =>
                    setExpanded(expanded === row.id ? null : row.id)
                  }
                >
                  <span className="harness-subagent-name">{row.label || row.kind}</span>
                  <span className="harness-subagent-label">
                    {row.kind} · {row.source === "durable" ? "历史" : "实时"}
                  </span>
                  <span className="harness-subagent-status">
                    {statusText(row)}
                    {row.progress ? ` · ${row.progress}` : ""}
                  </span>
                  {row.detail && !row.progress && (
                    <span className="harness-job-detail">{row.detail}</span>
                  )}
                </button>
                {jobRowKillable(row) && (
                  <button
                    type="button"
                    className={`ghost-button${armed === row.id ? " harness-job-kill-armed" : ""}`}
                    data-kill={row.id}
                    onClick={() => askKill(row)}
                  >
                    {armed === row.id ? "确认取消" : "取消"}
                  </button>
                )}
              </div>
              {expanded === row.id && (
                <JobOutputPane
                  key={row.id}
                  sessionId={sessionId}
                  row={rows.find((item) => item.id === row.id) ?? row}
                  observable={observable}
                />
              )}
            </li>
          );
        })}
        {visible.length === 0 && (
          <li className="harness-subagent-empty">还没有后台任务</li>
        )}
      </ul>
      {filter === "all" && settledRows.length > FOLD_LIMIT && (
        <button
          type="button"
          className="ghost-button"
          onClick={() => setSettledOpen(!settledOpen)}
        >
          {settledOpen ? "折叠已结束" : `显示全部 ${settledRows.length} 条已结束`}
        </button>
      )}
    </aside>
  );
}

function JobOutputPane({
  sessionId,
  row,
  observable,
}: {
  sessionId: string;
  row: JobRow;
  observable: boolean;
}) {
  const [output, setOutput] = useState<JobOutput | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const load = (from: number, append: boolean) => {
    if (!observable) return;
    setBusy(true);
    fetchJobOutput(sessionId, row.id, from)
      .then((value) => {
        setOutput((previous) =>
          append && previous !== null
            ? {
                ...value,
                chunks: [...previous.chunks, ...value.chunks],
              }
            : value,
        );
        setError(null);
      })
      .catch((reason: unknown) => setError(message(reason)))
      .finally(() => setBusy(false));
  };

  useEffect(() => {
    if (!observable) return;
    let live = true;
    fetchJobOutput(sessionId, row.id, 0)
      .then((value) => {
        if (!live) return;
        setOutput(value);
        setError(null);
      })
      .catch((reason: unknown) => {
        if (live) setError(message(reason));
      });
    return () => {
      live = false;
    };
  }, [sessionId, row.id, observable]);

  const marker = "… [更早的输出已丢失] …" + String.fromCharCode(10);
  const text =
    output?.chunks
      .map((chunk) => (chunk.gapBefore ? marker : "") + chunk.text)
      .join("") ?? "";

  return (
    <section
      className="harness-job-output"
      data-testid="job-output"
      data-job={row.id}
    >
      {!observable && (
        <p className="harness-meta">输出未持久化：该任务只在会话日志中留有最终状态。</p>
      )}
      {observable && (
        <>
          <pre className="harness-job-output-text">{text || "（暂无输出）"}</pre>
          {output?.lossy && (
            <p className="harness-meta">更早的输出已被保留策略丢弃。</p>
          )}
          {output !== null && output.next > 0 && (
            <div className="harness-job-output-actions">
              <span className="harness-meta">已读 {output.next} 字节</span>
              <button
                type="button"
                className="ghost-button"
                disabled={busy}
                onClick={() => load(output.next, true)}
              >
                读取新输出
              </button>
            </div>
          )}
        </>
      )}
      {error && (
        <div className="harness-banner" role="alert">
          {error}
        </div>
      )}
    </section>
  );
}

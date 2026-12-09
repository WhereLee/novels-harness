import { useCallback, useEffect, useRef, useState } from "react";
import {
  archiveWiki,
  buildBookMapAsync,
  consolidateKnowledgeAsync,
  getKnowledgeJob,
  getKnowledgeOverview,
  getKnowledgePriors,
  getKnowledgeProbes,
  getKnowledgeReports,
  getKnowledgeWiki,
  promoteWiki,
  runKnowledgeEvalAsync,
  selectPriorAsync,
} from "../api";
import type { KnowledgeJob } from "../api";
import type {
  KnowledgeOverview,
  KnowledgePriorItem,
  KnowledgeProbeItem,
  KnowledgeReports,
  KnowledgeWikiItem,
} from "../types";

type Tab = "overview" | "wiki" | "priors" | "probes" | "reports";

const TABS: Array<{ id: Tab; label: string }> = [
  { id: "overview", label: "概览" },
  { id: "wiki", label: "Wiki" },
  { id: "priors", label: "策略（实验）" },
  { id: "probes", label: "探针" },
  { id: "reports", label: "报告" },
];

function count(record: Record<string, number> | undefined, key: string): number {
  return record?.[key] ?? 0;
}

function percent(value: unknown): string {
  if (typeof value !== "number" || Number.isNaN(value)) return "—";
  return `${Math.round(value * 100)}%`;
}

function statusText(value: string | undefined): string {
  if (value === "active") return "生效";
  if (value === "candidate") return "候选";
  if (value === "disputed") return "待核";
  if (value === "archived") return "归档";
  if (value === "superseded") return "已替代";
  if (value === "passed") return "通过";
  if (value === "failed") return "未通过";
  if (value === "promoted") return "已晋升";
  if (value === "rejected") return "已拒绝";
  return value || "—";
}

function Metric({
  label,
  value,
  hint,
}: {
  label: string;
  value: string | number;
  hint?: string;
}) {
  return (
    <div className="knowledge-metric">
      <span>{label}</span>
      <strong>{value}</strong>
      {hint && <em>{hint}</em>}
    </div>
  );
}

export default function KnowledgePanel({
  bookId,
  onClose,
}: {
  bookId: string;
  onClose: () => void;
}) {
  const [tab, setTab] = useState<Tab>("overview");
  const [overview, setOverview] = useState<KnowledgeOverview | null>(null);
  const [wiki, setWiki] = useState<KnowledgeWikiItem[]>([]);
  const [priors, setPriors] = useState<KnowledgePriorItem[]>([]);
  const [probes, setProbes] = useState<KnowledgeProbeItem[]>([]);
  const [reports, setReports] = useState<KnowledgeReports | null>(null);
  const [query, setQuery] = useState("");
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState("");
  const [wikiBusy, setWikiBusy] = useState("");
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  const aliveRef = useRef(true);

  useEffect(() => {
    aliveRef.current = true;
    return () => {
      aliveRef.current = false;
    };
  }, []);

  // 知识任务可能跑几十分钟：提交后轮询，不占用长连接，避免网关超时。
  const waitForJob = useCallback(
    async (jobId: string): Promise<Record<string, unknown>> => {
      const deadline = Date.now() + 60 * 60 * 1000;
      while (aliveRef.current && Date.now() < deadline) {
        await new Promise((resolve) => setTimeout(resolve, 2000));
        if (!aliveRef.current) return {};
        const job = await getKnowledgeJob(bookId, jobId);
        if (job.status === "succeeded") return job.result ?? {};
        if (job.status === "failed") {
          throw new Error(job.error || "任务失败");
        }
      }
      if (!aliveRef.current) return {};
      throw new Error("任务超时，请稍后刷新查看结果。");
    },
    [bookId],
  );

  const refreshTab = useCallback(
    async (target: Tab, search = "") => {
      if (target === "wiki") {
        setWiki(await getKnowledgeWiki(bookId, search));
      } else if (target === "priors") {
        setPriors(await getKnowledgePriors(bookId));
      } else if (target === "probes") {
        setProbes(await getKnowledgeProbes(bookId));
      } else if (target === "reports") {
        setReports(await getKnowledgeReports(bookId));
      }
    },
    [bookId],
  );

  const refresh = useCallback(
    async (target: Tab = tab) => {
      setLoading(true);
      setError("");
      try {
        setOverview(await getKnowledgeOverview(bookId));
        await refreshTab(target, query);
      } catch (exc) {
        setError(exc instanceof Error ? exc.message : "知识库加载失败。");
      } finally {
        setLoading(false);
      }
    },
    [bookId, query, refreshTab, tab],
  );

  useEffect(() => {
    void refresh("overview");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [bookId]);

  useEffect(() => {
    void refreshTab(tab, "");
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tab]);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose]);

  const runAction = async (
    kind: string,
    label: string,
    submit: () => Promise<KnowledgeJob>,
  ) => {
    if (busy) return;
    setBusy(kind);
    setError("");
    setNotice("");
    try {
      const job = await submit();
      const result = await waitForJob(job.job_id);
      const status = String(result.status || result.compacted || "完成");
      const created = Number(result.wiki_created || 0);
      const priorsCreated = Number(result.priors_created || 0);
      const suffix =
        kind === "consolidate"
          ? ` · Wiki ${created} / 策略 ${priorsCreated}`
          : "";
      setNotice(`${label}：${status}${suffix}`);
      await refresh(tab);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : `${label}失败。`);
    } finally {
      setBusy("");
    }
  };

  const search = async () => {
    setLoading(true);
    try {
      setWiki(await getKnowledgeWiki(bookId, query));
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "搜索失败。");
    } finally {
      setLoading(false);
    }
  };

  const changeWiki = async (id: string, action: "promote" | "archive") => {
    if (wikiBusy) return;
    setWikiBusy(id);
    setError("");
    setNotice("");
    try {
      const entry =
        action === "promote"
          ? await promoteWiki(bookId, id)
          : await archiveWiki(bookId, id);
      setNotice(
        `${entry.page}：${action === "promote" ? "已启用" : "已归档"}`,
      );
      await refresh("wiki");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : "Wiki 操作失败。");
    } finally {
      setWikiBusy("");
    }
  };

  return (
    <div className="knowledge-layer" role="dialog" aria-modal="true" aria-label="知识库">
      <button
        className="knowledge-backdrop"
        aria-label="关闭知识库"
        onClick={onClose}
      />
      <aside className="knowledge-panel">
        <div className="knowledge-head">
          <div>
            <div className="drawer-kicker">长期积累</div>
            <div className="drawer-title">知识库</div>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="关闭">
            ×
          </button>
        </div>

        <div className="knowledge-tabs">
          {TABS.map((item) => (
            <button
              key={item.id}
              className={tab === item.id ? "is-active" : ""}
              onClick={() => {
                setTab(item.id);
                setNotice("");
                setError("");
              }}
            >
              {item.label}
            </button>
          ))}
        </div>

        <div className="knowledge-actions">
          <button
            className="btn btn-quiet"
            disabled={Boolean(busy)}
            onClick={() =>
              void runAction("book_map", "建阅读地图", () =>
                buildBookMapAsync(bookId),
              )
            }
          >
            {busy === "book_map" ? "建图中…" : "建阅读地图"}
          </button>
          <button
            className="btn btn-quiet"
            disabled={Boolean(busy)}
            onClick={() =>
              void runAction("consolidate", "整理", () =>
                consolidateKnowledgeAsync(bookId),
              )
            }
          >
            {busy === "consolidate" ? "整理中…" : "整理这本书"}
          </button>
          <button
            className="btn btn-quiet"
            disabled={Boolean(busy)}
            onClick={() =>
              void runAction("select", "评估策略", () =>
                selectPriorAsync(bookId),
              )
            }
          >
            {busy === "select" ? "评估中…" : "评估策略"}
          </button>
          <button
            className="btn btn-quiet"
            disabled={Boolean(busy)}
            onClick={() =>
              void runAction("eval", "跑回归", () =>
                runKnowledgeEvalAsync(bookId),
              )
            }
          >
            {busy === "eval" ? "评测中…" : "跑回归"}
          </button>
        </div>

        {notice && <div className="knowledge-notice">{notice}</div>}
        {error && <div className="inline-error">{error}</div>}

        <div className="knowledge-body">
          {loading && !overview ? (
            <div className="knowledge-empty">正在读取知识库…</div>
          ) : null}

          {tab === "overview" && overview && (
            <div className="knowledge-overview">
              <div className="knowledge-metrics">
                <Metric
                  label="Wiki"
                  value={count(overview.wiki, "active")}
                  hint={`候选 ${count(overview.wiki, "candidate")}`}
                />
                <Metric
                  label="策略"
                  value={count(overview.priors, "active")}
                  hint={`候选 ${count(overview.priors, "candidate")}`}
                />
                <Metric
                  label="探针"
                  value={count(overview.probes, "active")}
                  hint={`共 ${overview.probes.active ?? 0}`}
                />
                <Metric
                  label="Journal"
                  value={overview.journal}
                  hint="轮记录"
                />
              </div>
              <section className="knowledge-block">
                <div className="knowledge-block-title">
                  当前阅读策略（实验）
                </div>
                {overview.active_prior ? (
                  <p className="knowledge-prior-text">
                    {overview.active_prior.content}
                  </p>
                ) : (
                  <p className="knowledge-muted">
                    没有启用的阅读策略。
                  </p>
                )}
              </section>
              <section className="knowledge-block">
                <div className="knowledge-block-title">最近选择</div>
                {overview.last_selection ? (
                  <p className="knowledge-muted">
                    {statusText(overview.last_selection.status)}
                    {overview.last_selection.reason
                      ? ` · ${overview.last_selection.reason}`
                      : ""}
                  </p>
                ) : (
                  <p className="knowledge-muted">还没有评估记录。</p>
                )}
              </section>
              <section className="knowledge-block">
                <div className="knowledge-block-title">最近回归</div>
                {overview.last_eval ? (
                  <p className="knowledge-muted">
                    {statusText(overview.last_eval.status)}
                    {` · ${overview.last_eval.passed_count ?? 0}/${
                      overview.last_eval.total ?? 0
                    } · ${percent(overview.last_eval.pass_rate)}`}
                  </p>
                ) : (
                  <p className="knowledge-muted">还没有回归记录。</p>
                )}
              </section>
            </div>
          )}

          {tab === "wiki" && (
            <div>
              <div className="knowledge-search">
                <input
                  value={query}
                  placeholder="搜 Wiki：人物、武功、场景…"
                  onChange={(event) => setQuery(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") void search();
                  }}
                />
                <button className="btn btn-quiet" onClick={() => void search()}>
                  搜
                </button>
              </div>
              {wiki.length === 0 ? (
                <div className="knowledge-empty">
                  还没有 Wiki 条目。先点“整理这本书”。
                </div>
              ) : (
                <div className="knowledge-list">
                  {wiki.map((item) => (
                    <article key={`${item.id}:${item.version}`} className="knowledge-item">
                      <div className="knowledge-item-head">
                        <strong>{item.page}</strong>
                        <span className={`knowledge-badge is-${item.status}`}>
                          {statusText(item.status)}
                        </span>
                      </div>
                      <p>{item.claim}</p>
                      <div className="knowledge-meta">
                        {item.sources[0]
                          ? `第 ${item.sources[0].chapter} 章 第 ${item.sources[0].start} 行`
                          : "无来源"}
                        {` · ${item.confidence}`}
                      </div>
                      <div className="knowledge-item-actions">
                        {item.status === "candidate" ||
                        item.status === "disputed" ? (
                          <button
                            className="text-btn"
                            disabled={wikiBusy === item.id}
                            onClick={() => void changeWiki(item.id, "promote")}
                          >
                            {wikiBusy === item.id ? "处理中…" : "启用"}
                          </button>
                        ) : null}
                        {item.status === "active" ? (
                          <button
                            className="text-btn"
                            disabled={wikiBusy === item.id}
                            onClick={() => void changeWiki(item.id, "archive")}
                          >
                            {wikiBusy === item.id ? "处理中…" : "归档"}
                          </button>
                        ) : null}
                      </div>
                    </article>
                  ))}
                </div>
              )}
            </div>
          )}

          {tab === "priors" && (
            <div className="knowledge-list">
              {priors.length === 0 ? (
                <div className="knowledge-empty">
                  还没有阅读策略候选。
                </div>
              ) : (
                priors.map((item) => (
                  <article key={`${item.id}:${item.version}`} className="knowledge-item">
                    <div className="knowledge-item-head">
                      <strong>{item.id}</strong>
                      <span className={`knowledge-badge is-${item.status}`}>
                        {statusText(item.status)}
                      </span>
                    </div>
                    <p className="knowledge-prior-text">{item.content}</p>
                    <div className="knowledge-meta">
                      {item.confidence} · {item.evidence_ids.length} 条证据
                    </div>
                  </article>
                ))
              )}
            </div>
          )}

          {tab === "probes" && (
            <div className="knowledge-list">
              {probes.length === 0 ? (
                <div className="knowledge-empty">还没有探针。</div>
              ) : (
                probes.map((item) => (
                  <article key={item.id} className="knowledge-item">
                    <div className="knowledge-item-head">
                      <strong>{item.kind}</strong>
                      <span className={`knowledge-badge is-${item.status}`}>
                        {statusText(item.status)}
                      </span>
                    </div>
                    <p>{item.question}</p>
                    <div className="knowledge-meta">
                      {item.holdout ? "holdout" : "selection"} ·{" "}
                      {JSON.stringify(item.expect)}
                    </div>
                  </article>
                ))
              )}
            </div>
          )}

          {tab === "reports" && (
            <div className="knowledge-reports">
              <section className="knowledge-block">
                <div className="knowledge-block-title">策略选择</div>
                <pre>{JSON.stringify(reports?.selection ?? null, null, 2)}</pre>
              </section>
              <section className="knowledge-block">
                <div className="knowledge-block-title">回归评测</div>
                <pre>{JSON.stringify(reports?.eval ?? null, null, 2)}</pre>
              </section>
            </div>
          )}
        </div>
      </aside>
    </div>
  );
}

import { useEffect, useState } from "react";
import type { ProcessStep } from "../../types";

function useNow(active: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!active) return;
    const handle = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(handle);
  }, [active]);
  return now;
}

function seconds(ms: number): string {
  return `${(Math.max(0, ms) / 1000).toFixed(1)}s`;
}

function StepLine({ step }: { step: ProcessStep }) {
  return (
    <div className={`progress-row is-${step.status}`}>
      <span className="progress-dot" aria-hidden="true" />
      <span className="progress-label">{step.label}</span>
      {step.detail ? (
        <span className="progress-detail">{step.detail}</span>
      ) : null}
    </div>
  );
}

type LiveProps = {
  steps: ProcessStep[];
  startedAt?: number;
  writing: boolean;
};

/** In-turn narration: current step first, settled steps fold behind a toggle. */
export function TurnProgress({ steps, startedAt, writing }: LiveProps) {
  const [open, setOpen] = useState(false);
  const now = useNow(Boolean(startedAt));
  const settled = steps.filter((step) => step.status === "done");
  const running = steps.find((step) => step.status === "running") ?? null;
  const elapsed = startedAt ? seconds(now - startedAt) : "";

  return (
    <div className="turn-progress" data-testid="turn-progress" aria-live="polite">
      {settled.length > 0 ? (
        <button
          type="button"
          className="progress-toggle"
          aria-expanded={open}
          onClick={() => setOpen((value) => !value)}
        >
          {open ? "收起过程" : `已完成 ${settled.length} 步`}
        </button>
      ) : null}
      {open ? (
        <div className="progress-done">
          {settled.map((step) => (
            <StepLine key={step.id} step={step} />
          ))}
        </div>
      ) : null}
      {writing ? (
        <div className="progress-row is-running" data-testid="progress-writing">
          <span className="progress-dot" aria-hidden="true" />
          <span className="progress-label">正在写答案</span>
          <span className="progress-time">{elapsed}</span>
        </div>
      ) : running ? (
        <div className="progress-row is-running" data-testid="progress-current">
          <span className="progress-dot" aria-hidden="true" />
          <span className="progress-label">{running.label}</span>
          {running.detail ? (
            <span className="progress-detail">{running.detail}</span>
          ) : null}
          <span className="progress-time">{elapsed}</span>
        </div>
      ) : (
        <div className="progress-row is-running" data-testid="progress-thinking">
          <span className="progress-dot" aria-hidden="true" />
          <span className="progress-label">
            {steps.length > 0 ? "正在组织答案" : "思考中"}
          </span>
          <span className="progress-time">{elapsed}</span>
        </div>
      )}
    </div>
  );
}

type SummaryProps = {
  steps: ProcessStep[];
  durationMs?: number;
};

/** Settled narration folds to one quiet line above the citations. */
export function ProgressSummary({ steps, durationMs }: SummaryProps) {
  const [open, setOpen] = useState(false);
  const label = `过程 ${steps.length} 步${
    durationMs && durationMs > 0 ? ` · ${seconds(durationMs)}` : ""
  }`;
  return (
    <div className="progress-summary" data-testid="progress-summary">
      <button
        type="button"
        className="progress-toggle"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {open ? "收起过程" : label}
      </button>
      {open ? (
        <div className="progress-done">
          {steps.map((step) => (
            <StepLine key={step.id} step={step} />
          ))}
        </div>
      ) : null}
    </div>
  );
}

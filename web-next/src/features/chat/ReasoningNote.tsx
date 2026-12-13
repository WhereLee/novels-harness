import { useEffect, useRef, useState } from "react";

type Props = {
  text: string;
  live?: boolean;
};

/** Model thinking: explicit and collapsible once settled, plain while live. */
export function ReasoningNote({ text, live = false }: Props) {
  const [open, setOpen] = useState(false);
  const liveRef = useRef<HTMLParagraphElement>(null);
  useEffect(() => {
    const node = liveRef.current;
    if (live && node) node.scrollTop = node.scrollHeight;
  }, [text, live]);
  const trimmed = text.trim();
  if (!trimmed) return null;
  const chars = trimmed.length;

  if (live) {
    return (
      <div className="reasoning reasoning-live" data-testid="reasoning-live">
        <p className="reasoning-label">思考中 · {chars} 字</p>
        <p className="reasoning-text" ref={liveRef}>
          {trimmed}
        </p>
      </div>
    );
  }

  return (
    <div className="reasoning" data-testid="reasoning-note">
      <button
        type="button"
        className="progress-toggle"
        aria-expanded={open}
        onClick={() => setOpen((value) => !value)}
      >
        {open ? "收起思考" : `思考过程 · ${chars} 字`}
      </button>
      {open ? <p className="reasoning-text">{trimmed}</p> : null}
    </div>
  );
}

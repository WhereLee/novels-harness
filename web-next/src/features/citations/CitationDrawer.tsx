import * as Dialog from "@radix-ui/react-dialog";
import { useEffect, useState } from "react";
import { readChapter } from "../../api";
import type { Citation } from "../../types";
import { CloseIcon } from "../../ui/icons";

type Props = {
  bookId: string;
  citations: Citation[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRestoreFocus?: () => void;
};

function normalize(text: string): string {
  return text
    .replace(/^\s*\d+\t/gm, "")
    .replace(/[^\p{L}\p{N}]/gu, "");
}

export function CitationDrawer({
  bookId,
  citations,
  open,
  onOpenChange,
  onRestoreFocus,
}: Props) {
  const [index, setIndex] = useState(0);
  const citation = citations[Math.min(index, citations.length - 1)];
  const [text, setText] = useState(citation?.text ?? "");
  const [title, setTitle] = useState(citation?.title ?? "");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [mismatch, setMismatch] = useState(false);

  /* eslint-disable react-hooks/set-state-in-effect --
     Fetch lifecycle for the selected citation. */
  useEffect(() => {
    if (!open || !citation) return;
    let cancelled = false;
    setLoading(true);
    setError("");
    setMismatch(false);
    readChapter(bookId, citation.chapter, citation.line, citation.end, 8)
      .then((data) => {
        if (cancelled) return;
        const expected = normalize(citation.text);
        const fetched = normalize(data.text);
        setMismatch(Boolean(expected) && !fetched.includes(expected));
        setText(data.text);
        setTitle(data.title || citation.title);
      })
      .catch((exc) => {
        if (cancelled) return;
        setError(exc instanceof Error ? exc.message : "读不到这一段。");
      })
      .finally(() => {
        if (!cancelled) setLoading(false);
      });
    return () => {
      cancelled = true;
    };
  }, [bookId, citation, open]);
  /* eslint-enable react-hooks/set-state-in-effect */

  if (!citation) return null;

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (next) setIndex(0);
        onOpenChange(next);
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="dialog-overlay" />
        <Dialog.Content
          className="dialog-content citation"
          onCloseAutoFocus={(event) => {
            event.preventDefault();
            onRestoreFocus?.();
          }}
        >
          <div className="drawer-head">
            <div>
              <p className="drawer-kicker">原文</p>
              <Dialog.Title className="drawer-title">{title}</Dialog.Title>
              <Dialog.Description className="citation-meta">
                {citation.title || `第 ${citation.chapter} 章`} · 第{" "}
                {citation.line} 行起
                {citations.length > 1
                  ? ` · 第 ${index + 1} / ${citations.length} 处`
                  : ""}
              </Dialog.Description>
            </div>
            <Dialog.Close className="icon-button" aria-label="关闭">
              <CloseIcon />
            </Dialog.Close>
          </div>

          {citations.length > 1 && (
            <div className="citation-switch" aria-label="切换引用">
              {citations.map((item, itemIndex) => (
                <button
                  key={`${item.chapter}:${item.line}:${itemIndex}`}
                  className={itemIndex === index ? "is-active" : ""}
                  onClick={() => setIndex(itemIndex)}
                >
                  {item.title || `第 ${item.chapter} 章`} · {item.line}
                </button>
              ))}
            </div>
          )}

          {citation.text && (
            <blockquote className="citation-quote">{citation.text}</blockquote>
          )}

          {mismatch && (
            <div className="citation-error">
              引用与当前正文不一致，可能来自旧正文；下面是当前正文。
            </div>
          )}
          {error ? (
            <div className="citation-error">{error}</div>
          ) : loading ? (
            <div className="citation-loading">正在翻原文…</div>
          ) : (
            <pre className="citation-source">{text}</pre>
          )}

          <p className="drawer-foot">引用只用于回到原文；不是替你下结论。</p>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

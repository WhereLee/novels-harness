import * as Dialog from "@radix-ui/react-dialog";
import { useEffect, useState } from "react";
import { isAbortError } from "../../lib/errors";
import type { Citation } from "../../types";
import { CloseIcon } from "../../ui/icons";
import { loadCitationSource } from "./source";

type Props = {
  bookId: string;
  citations: Citation[];
  open: boolean;
  onOpenChange: (open: boolean) => void;
  onRestoreFocus?: () => void;
};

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

  // Depend on the selected citation's primitive fields, not on its object
  // identity: a parent re-render that hands over an equal citation must not
  // trigger a second request.
  const chapter = citation?.chapter;
  const line = citation?.line;
  const end = citation?.end;
  const quote = citation?.text;
  const citationTitle = citation?.title;

  /* eslint-disable react-hooks/set-state-in-effect --
     Fetch lifecycle for the selected citation. */
  useEffect(() => {
    if (
      !open ||
      chapter === undefined ||
      line === undefined ||
      quote === undefined
    ) {
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setMismatch(false);
    loadCitationSource(
      {
        bookId,
        chapter,
        line,
        end,
        quote,
        fallbackTitle: citationTitle ?? "",
      },
      controller.signal,
    )
      .then((source) => {
        if (controller.signal.aborted) return;
        setMismatch(source.mismatch);
        setText(source.text);
        setTitle(source.title);
      })
      .catch((exc) => {
        if (controller.signal.aborted || isAbortError(exc)) return;
        setError(exc instanceof Error ? exc.message : "读不到这一段。");
      })
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [bookId, open, chapter, line, end, quote, citationTitle]);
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

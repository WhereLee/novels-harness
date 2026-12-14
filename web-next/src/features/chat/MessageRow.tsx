import type { ChatMessage, Citation } from "../../types";
import { QuoteIcon } from "../../ui/icons";
import { ReasoningNote } from "./ReasoningNote";
import { RichText } from "./RichText";
import { ProgressSummary } from "./TurnProgress";
import { hiddenCitationCount, readerCitations } from "./citations";
import { isInterruptedStatus, messagePhase } from "./messageState";

type Props = {
  message: ChatMessage;
  onCitations: (citations: Citation[]) => void;
};

export function MessageRow({ message, onCitations }: Props) {
  if (message.role === "user") {
    return <div className="message-user">{message.content}</div>;
  }

  const citations = message.staleCorpus ? [] : message.citations ?? [];
  const visible = readerCitations(citations);
  const hiddenCount = hiddenCitationCount(citations);
  const phase = messagePhase(message.status);
  const interrupted = isInterruptedStatus(message.status);

  return (
    <article className="message-assistant">
      <div className="assistant-mark" aria-hidden="true">
        书
      </div>
      <div className="assistant-content">
        {message.reasoning?.trim() ? (
          <ReasoningNote text={message.reasoning} />
        ) : null}
        {message.content.trim() ? (
          <RichText text={message.content} />
        ) : null}

        {message.process && message.process.length > 0 ? (
          <ProgressSummary
            steps={message.process}
            durationMs={message.elapsedMs}
          />
        ) : null}

        {visible.length > 0 && (
          <button
            className="citation-link"
            onClick={() => onCitations(visible)}
          >
            <QuoteIcon />
            引用 {visible.length} 处
          </button>
        )}
        {hiddenCount > 0 && (
          <button
            className="citation-note citation-more"
            onClick={() => onCitations(citations)}
          >
            查看全部 {citations.length} 处引用
          </button>
        )}
        {citations.length > 0 && visible.length === 0 && (
          <span className="citation-note">本轮未引用原句</span>
        )}
        {!interrupted &&
          message.observedSpans === 0 &&
          message.content.trim() && (
            <span className="citation-note">本轮未查原文</span>
          )}

        {message.staleCorpus && (
          <div className="message-note">
            这条回答基于旧正文，替换后仅作历史保留。
          </div>
        )}
        {phase === "stopped" && <div className="message-note">这次已停止。</div>}
        {phase === "failed" && (
          <div className="message-note">
            这次没有答好。
            {message.errorDetail
              ? `（${message.errorDetail.slice(0, 120)}）`
              : ""}
          </div>
        )}
      </div>
    </article>
  );
}

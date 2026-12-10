import type { SessionDetail } from "../../api";
import type { ChatMessage } from "../../types";

export function turnsToMessages(turns: SessionDetail["turns"]): ChatMessage[] {
  const visible = turns.filter((turn, index) => {
    if (
      turn.status !== "cancelled" &&
      turn.status !== "error" &&
      turn.status !== "failed"
    ) {
      return true;
    }
    const next = turns[index + 1];
    return !next || next.question.trim() !== turn.question.trim();
  });

  const messages: ChatMessage[] = [];
  visible.forEach((turn, index) => {
    messages.push({
      id: `u-${index}`,
      role: "user",
      content: turn.question,
    });
    if (turn.answer) {
      messages.push({
        id: `a-${index}`,
        role: "assistant",
        content: turn.answer,
        citations: turn.citations,
        staleCorpus: turn.stale_corpus,
        observedSpans: turn.observed_spans ?? undefined,
        status: turn.status,
        errorDetail: turn.error,
        process: turn.process,
        reasoning: turn.reasoning,
        elapsedMs: turn.elapsed_ms,
        timings: turn.timings,
        protocol: turn.protocol,
        turnId: turn.turn_id,
      });
    } else if (
      turn.status === "cancelled" ||
      turn.status === "error" ||
      turn.status === "failed" ||
      turn.status === "interrupted"
    ) {
      messages.push({
        id: `a-${index}`,
        role: "assistant",
        content:
          turn.status === "cancelled"
            ? "（已停止）"
            : turn.status === "interrupted"
              ? "（这一轮在服务重启时中断）"
              : "（这次没有答完）",
        status: turn.status,
        errorDetail: turn.error,
        process: turn.process,
        reasoning: turn.reasoning,
      });
    }
  });
  return messages;
}

export function starterPrompts(angles: string[]): string[] {
  const prompts = angles.slice(0, 3).map((angle) => `聊聊：${angle}`);
  if (prompts.length > 0) return prompts;
  return [
    "这本书里，你最想先聊谁？",
    "哪一段你最先想聊？",
    "这本书最打动你的是什么？",
  ];
}

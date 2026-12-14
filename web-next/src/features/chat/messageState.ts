export type MessagePhase = "stopped" | "failed" | "none";

const STOPPED_STATUSES: ReadonlySet<string> = new Set([
  "cancelled",
  "interrupted",
  "aborted",
]);

const FAILED_STATUSES: ReadonlySet<string> = new Set(["failed", "error"]);

/**
 * Structured message outcome. The stop/failure notes are driven by this
 * status mapping, never by the wording of the rendered answer text.
 */
export function messagePhase(status?: string): MessagePhase {
  if (typeof status !== "string" || status === "") return "none";
  if (STOPPED_STATUSES.has(status)) return "stopped";
  if (FAILED_STATUSES.has(status)) return "failed";
  return "none";
}

/** True for any terminal non-success status (stop or failure). */
export function isInterruptedStatus(status?: string): boolean {
  return messagePhase(status) !== "none";
}

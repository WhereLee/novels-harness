export type SendKeyInput = {
  key: string;
  shiftKey: boolean;
  /** IME composition flag from the native keyboard event. */
  isComposing?: boolean;
};

/**
 * Enter submits the draft unless Shift is held or an IME composition is in
 * progress (e.g. confirming Chinese candidates with Enter).
 */
export function isSendEnter(event: SendKeyInput): boolean {
  if (event.key !== "Enter" || event.shiftKey) return false;
  return event.isComposing !== true;
}

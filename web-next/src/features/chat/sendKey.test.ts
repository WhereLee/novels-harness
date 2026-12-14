import { describe, expect, it } from "vitest";
import { isSendEnter } from "./sendKey";

describe("isSendEnter", () => {
  it("sends on a plain Enter", () => {
    expect(isSendEnter({ key: "Enter", shiftKey: false })).toBe(true);
  });

  it("does not send while an IME composition is active", () => {
    expect(
      isSendEnter({ key: "Enter", shiftKey: false, isComposing: true }),
    ).toBe(false);
  });

  it("does not send on Shift+Enter", () => {
    expect(
      isSendEnter({ key: "Enter", shiftKey: true, isComposing: false }),
    ).toBe(false);
  });

  it("ignores other keys", () => {
    expect(isSendEnter({ key: "a", shiftKey: false, isComposing: false })).toBe(
      false,
    );
  });
});

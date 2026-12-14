import { describe, expect, it } from "vitest";
import { isInterruptedStatus, messagePhase } from "./messageState";

describe("messagePhase", () => {
  it("maps stop statuses to stopped", () => {
    for (const status of ["cancelled", "interrupted", "aborted"]) {
      expect(messagePhase(status)).toBe("stopped");
    }
  });

  it("maps failure statuses to failed", () => {
    for (const status of ["failed", "error"]) {
      expect(messagePhase(status)).toBe("failed");
    }
  });

  it("treats normal and unknown statuses as none", () => {
    expect(messagePhase("completed")).toBe("none");
    expect(messagePhase("running")).toBe("none");
    expect(messagePhase(undefined)).toBe("none");
    expect(messagePhase("")).toBe("none");
  });

  it("treats every non-none phase as interrupted", () => {
    expect(isInterruptedStatus("cancelled")).toBe(true);
    expect(isInterruptedStatus("failed")).toBe(true);
    expect(isInterruptedStatus("completed")).toBe(false);
    expect(isInterruptedStatus(undefined)).toBe(false);
  });
});

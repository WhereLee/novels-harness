import { describe, expect, it } from "vitest";

import { formatElapsed } from "./format";

describe("formatElapsed", () => {
  it("hides the timer before one second", () => {
    expect(formatElapsed(0)).toBe("");
    expect(formatElapsed(999)).toBe("");
  });

  it("shows seconds under a minute and m:ss above", () => {
    expect(formatElapsed(1_000)).toBe("1 秒");
    expect(formatElapsed(59_900)).toBe("59 秒");
    expect(formatElapsed(65_000)).toBe("1:05");
    expect(formatElapsed(3_600_000)).toBe("60:00");
  });
});

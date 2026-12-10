import { describe, expect, it } from "vitest";
import { starterPrompts } from "./messages";

describe("starterPrompts", () => {
  it("uses the book angles first", () => {
    expect(starterPrompts(["郭靖", "黄蓉", "武功", "其他"])).toEqual([
      "聊聊：郭靖",
      "聊聊：黄蓉",
      "聊聊：武功",
    ]);
  });

  it("falls back to generic reader prompts", () => {
    expect(starterPrompts([])[0]).toBe("这本书里，你最想先聊谁？");
  });
});

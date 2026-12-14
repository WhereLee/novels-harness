import { describe, expect, it } from "vitest";
import type { Citation } from "../../types";
import { hiddenCitationCount, readerCitations } from "./citations";

function citation(index: number, kind = "quoted"): Citation {
  return {
    chapter: 1,
    title: "第一章",
    line: index,
    text: `原文 ${index}`,
    kind,
  };
}

describe("reader citations", () => {
  it("caps quoted citations and reports how many stay hidden", () => {
    const citations = [1, 2, 3, 4, 5].map((index) => citation(index));
    expect(readerCitations(citations)).toHaveLength(3);
    expect(hiddenCitationCount(citations)).toBe(2);
  });

  it("counts non-quoted citations as hidden too", () => {
    const citations = [citation(1), citation(2, "referenced"), citation(3, "related")];
    expect(readerCitations(citations)).toHaveLength(1);
    expect(hiddenCitationCount(citations)).toBe(2);
  });

  it("reports nothing hidden when every citation fits", () => {
    const citations = [citation(1), citation(2)];
    expect(hiddenCitationCount(citations)).toBe(0);
    expect(readerCitations(citations)).toHaveLength(2);
  });
});

import type { Citation } from "../../types";

export const READER_CITATION_LIMIT = 3;

/** Citations the reader link opens: quoted passages only, capped. */
export function readerCitations(citations: readonly Citation[]): Citation[] {
  return citations
    .filter((citation) => citation.kind === "quoted")
    .slice(0, READER_CITATION_LIMIT);
}

/** Citations beyond the reader cap, always reachable through the expand link. */
export function hiddenCitationCount(citations: readonly Citation[]): number {
  return Math.max(0, citations.length - readerCitations(citations).length);
}

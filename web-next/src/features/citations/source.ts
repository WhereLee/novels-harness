import { readChapter } from "../../api";

export const SOURCE_CONTEXT_LINES = 8;

export type CitationSourceInput = {
  bookId: string;
  chapter: number;
  line: number;
  end?: number;
  quote: string;
  fallbackTitle: string;
};

export type CitationSource = {
  text: string;
  title: string;
  mismatch: boolean;
};

export function normalizeCitationText(text: string): string {
  return text
    .replace(/^\s*\d+\t/gm, "")
    .replace(/[^\p{L}\p{N}]/gu, "");
}

/**
 * Fetch the chapter window behind one citation and compare it with the quoted
 * text. Accepts an AbortSignal so a superseded or unmounted drawer aborts the
 * in-flight request instead of leaving it running.
 */
export async function loadCitationSource(
  input: CitationSourceInput,
  signal?: AbortSignal,
): Promise<CitationSource> {
  const data = await readChapter(
    input.bookId,
    input.chapter,
    input.line,
    input.end,
    SOURCE_CONTEXT_LINES,
    signal,
  );
  const expected = normalizeCitationText(input.quote);
  const fetched = normalizeCitationText(data.text);
  return {
    text: data.text,
    title: data.title || input.fallbackTitle,
    mismatch: Boolean(expected) && !fetched.includes(expected),
  };
}

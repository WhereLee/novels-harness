import type { SessionSummary } from "../../types";
import { groupLabel } from "../../lib/format";

export const GROUP_ORDER = ["今天", "昨天", "最近七天", "更早"] as const;

/**
 * Sessions shown in the sidebar, newest first. Every session stays listed
 * (including ones without any answer yet) so the delete entry is reachable for
 * all of them; only the search query filters rows.
 */
export function visibleSessions(
  sessions: readonly SessionSummary[],
  query: string,
): SessionSummary[] {
  const needle = query.trim().toLowerCase();
  return sessions
    .filter(
      (session) =>
        !needle || (session.title || "").toLowerCase().includes(needle),
    )
    .sort(
      (a, b) =>
        new Date(b.updated_at).getTime() - new Date(a.updated_at).getTime(),
    );
}

export function groupSessions(
  sessions: readonly SessionSummary[],
): Array<[string, SessionSummary[]]> {
  const byGroup = new Map<string, SessionSummary[]>();
  for (const session of sessions) {
    const label = groupLabel(session.updated_at);
    const bucket = byGroup.get(label);
    if (bucket) bucket.push(session);
    else byGroup.set(label, [session]);
  }
  return GROUP_ORDER.filter((label) => byGroup.has(label)).map(
    (label) => [label, byGroup.get(label) as SessionSummary[]] as const,
  );
}

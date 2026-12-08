/**
 * Read-only extraction of the owner review point OR-9 (research watch list) from the research
 * terminal overview. Fail closed: if the overview has no well-formed OR-9 entry the gate is
 * UNAVAILABLE, never assumed satisfied. This is a stub for preparation only; it does not read,
 * select or approve a watch list and drives no alert, monitor or notification.
 */

export const WATCHLIST_STUB_BANNER =
  "Preparation view only — no alerts, no monitoring, no notifications are sent or scheduled. Research evidence is never executable authority.";

/** The two unresolved states a draft watch list can carry (see ``research_watchlist_v1.py``). */
export const WATCHLIST_UNRESOLVED_CODES: ReadonlyArray<{ code: string; meaning: string }> = [
  { code: "MISSING_OWNER_WATCH_SELECTION_OR_9", meaning: "The owner has not chosen any candidates to watch." },
  { code: "MISSING_OWNER_APPROVAL_OR_9", meaning: "The owner has not recorded an approver and approval date." },
];

export type WatchlistGate = { status: "OPEN" | "SATISFIED"; topic: string; evidence: string };

function isObj(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** The OR-9 gate of a terminal overview, or ``null`` when it is absent, duplicated or malformed. */
export function parseWatchlistGate(overview: unknown): WatchlistGate | null {
  if (!isObj(overview) || !Array.isArray(overview.owner_gates)) return null;
  const matches = overview.owner_gates.filter((gate) => isObj(gate) && gate.gate === "OR-9");
  if (matches.length !== 1) return null;
  const gate = matches[0] as Record<string, unknown>;
  if (gate.status !== "OPEN" && gate.status !== "SATISFIED") return null;
  if (typeof gate.topic !== "string" || gate.topic.length === 0 || gate.topic.length > 200) return null;
  if (typeof gate.evidence !== "string" || gate.evidence.length > 300) return null;
  return { status: gate.status, topic: gate.topic, evidence: gate.evidence };
}

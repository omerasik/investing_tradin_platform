/**
 * Validated parser for the server's ``OpportunityReviewPage`` (``opportunity-review-v1``).
 *
 * The page is a bounded review queue of what evidence each instrument/candidate still lacks. It
 * carries no rank, score, expected return, size, order, side or readiness flag, and this parser
 * fails closed (returns ``null``) if any such key appears at any depth, if any key outside the
 * known shape appears, or if any fixed marker (authority, claim, schema, ordering) differs.
 * Nothing is defaulted or repaired: a malformed page is UNAVAILABLE, never partially shown.
 */

export const OPPORTUNITY_REVIEW_BANNER = "For review only: no ranking, no expected return, no position size, and nothing here is an order.";
export const OPPORTUNITY_REVIEW_LIMIT = 50;

export const OPPORTUNITY_FORBIDDEN_KEYS: ReadonlySet<string> = new Set([
  "rank", "score", "expected_return", "size", "order", "buy", "sell", "ready",
]);

export type MissingEvidenceCode =
  | "MISSING_WATCHLIST_APPROVAL" | "MISSING_ACCOUNT" | "MISSING_NET_COST_ASSUMPTIONS"
  | "HOLDOUT_UNOPENED" | "MISSING_VALUATION";

/** Fixed presentation of each missing-evidence code; the gate mirrors the server's owner review point. */
export const MISSING_EVIDENCE_LABELS: Readonly<Record<MissingEvidenceCode, { gate: string | null; label: string }>> = {
  MISSING_WATCHLIST_APPROVAL: { gate: "OR-9", label: "Not on the owner-approved research watch list" },
  MISSING_ACCOUNT: { gate: "OR-11", label: "No account bound by authorized exit criteria" },
  MISSING_NET_COST_ASSUMPTIONS: { gate: "OR-6", label: "Net-of-cost assumptions not approved (gross results only)" },
  HOLDOUT_UNOPENED: { gate: "OR-7", label: "Holdout not opened for the current cycle" },
  MISSING_VALUATION: { gate: null, label: "No valuation evidence loaded" },
};

export type OpportunityReviewItem = {
  instrument: string;
  study_id: string;
  trial_id: string;
  as_of: string;
  evidence_class: string;
  authority: "NOT_VALIDATED";
  signal_claim: string | null;
  signal_decided_at: string | null;
  watchlist_status: "APPROVED_ACTIVE" | "NOT_IN_ACTIVE_WATCHLIST";
  lifecycle_stage: string | null;
  missing_evidence: MissingEvidenceCode[];
  owner_gates: string[];
  reasons: string[];
};

export type OpportunityReviewPage = {
  state: "AVAILABLE" | "UNAVAILABLE";
  as_of: string;
  limit: number;
  returned: number;
  truncated: boolean;
  ordering: "INSTRUMENT_STUDY_TRIAL_ASCENDING_NOT_A_PREFERENCE";
  items: OpportunityReviewItem[];
  reasons: string[];
  claim: "REVIEW_QUEUE_NOT_A_RANKING_OR_RECOMMENDATION";
  schema_version: "opportunity-review-v1";
  content_hash: string;
};

const PAGE_KEYS = [
  "state", "as_of", "limit", "returned", "truncated", "ordering", "items", "reasons", "claim", "schema_version", "content_hash",
] as const;
const ITEM_KEYS = [
  "instrument", "study_id", "trial_id", "as_of", "evidence_class", "authority", "signal_claim", "signal_decided_at",
  "watchlist_status", "lifecycle_stage", "missing_evidence", "owner_gates", "reasons",
] as const;
const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
const HASH = /^[0-9a-f]{64}$/;
const GATE = /^OR-\d{1,2}$/;
const CODE = /^[A-Z][A-Z0-9_]{0,95}$/;

type Obj = Record<string, unknown>;

function isObj(value: unknown): value is Obj {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

/** True if a forbidden key appears at any depth (case-insensitive), mirroring the server guard. */
export function hasForbiddenOpportunityKey(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(hasForbiddenOpportunityKey);
  if (!isObj(value)) return false;
  return Object.entries(value).some(([key, inner]) => OPPORTUNITY_FORBIDDEN_KEYS.has(key.toLowerCase()) || hasForbiddenOpportunityKey(inner));
}

function exactKeys(value: Obj, keys: readonly string[]): boolean {
  const own = Object.keys(value);
  return own.length === keys.length && keys.every((key) => Object.prototype.hasOwnProperty.call(value, key));
}

function isInstant(value: unknown): value is string {
  return typeof value === "string" && value.length <= 64 && !Number.isNaN(Date.parse(value));
}

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0;
}

function codeList(value: unknown, pattern: RegExp): string[] | null {
  if (!Array.isArray(value) || value.length > 64) return null;
  return value.every((entry) => typeof entry === "string" && pattern.test(entry)) ? (value as string[]) : null;
}

function nullableCode(value: unknown): string | null | undefined {
  if (value === null) return null;
  return typeof value === "string" && CODE.test(value) ? value : undefined;
}

function parseItem(raw: unknown): OpportunityReviewItem | null {
  if (!isObj(raw) || !exactKeys(raw, ITEM_KEYS)) return null;
  const missing = codeList(raw.missing_evidence, CODE);
  const gates = codeList(raw.owner_gates, GATE);
  const reasons = codeList(raw.reasons, CODE);
  const signalClaim = nullableCode(raw.signal_claim);
  const stage = nullableCode(raw.lifecycle_stage);
  if (!missing || !gates || !reasons || signalClaim === undefined || stage === undefined) return null;
  if (!missing.every((code) => Object.prototype.hasOwnProperty.call(MISSING_EVIDENCE_LABELS, code))) return null;
  if (typeof raw.instrument !== "string" || raw.instrument.length === 0 || raw.instrument.length > 128) return null;
  if (typeof raw.study_id !== "string" || !UUID.test(raw.study_id)) return null;
  if (typeof raw.trial_id !== "string" || !UUID.test(raw.trial_id)) return null;
  if (!isInstant(raw.as_of)) return null;
  if (raw.signal_decided_at !== null && !isInstant(raw.signal_decided_at)) return null;
  if (typeof raw.evidence_class !== "string" || raw.evidence_class.length === 0 || raw.evidence_class.length > 128) return null;
  if (raw.authority !== "NOT_VALIDATED") return null;
  if (raw.watchlist_status !== "APPROVED_ACTIVE" && raw.watchlist_status !== "NOT_IN_ACTIVE_WATCHLIST") return null;
  return {
    instrument: raw.instrument, study_id: raw.study_id, trial_id: raw.trial_id, as_of: raw.as_of,
    evidence_class: raw.evidence_class, authority: "NOT_VALIDATED", signal_claim: signalClaim,
    signal_decided_at: raw.signal_decided_at, watchlist_status: raw.watchlist_status, lifecycle_stage: stage,
    missing_evidence: missing as MissingEvidenceCode[], owner_gates: gates, reasons,
  };
}

/** Returns the validated page, or ``null`` on any shape mismatch, forbidden key, or broken fixed marker. */
export function parseOpportunityReview(raw: unknown): OpportunityReviewPage | null {
  if (!isObj(raw) || hasForbiddenOpportunityKey(raw) || !exactKeys(raw, PAGE_KEYS)) return null;
  if (raw.state !== "AVAILABLE" && raw.state !== "UNAVAILABLE") return null;
  if (!isInstant(raw.as_of)) return null;
  if (!isCount(raw.limit) || raw.limit < 1 || raw.limit > 100 || !isCount(raw.returned)) return null;
  if (typeof raw.truncated !== "boolean") return null;
  if (raw.ordering !== "INSTRUMENT_STUDY_TRIAL_ASCENDING_NOT_A_PREFERENCE") return null;
  if (raw.claim !== "REVIEW_QUEUE_NOT_A_RANKING_OR_RECOMMENDATION") return null;
  if (raw.schema_version !== "opportunity-review-v1") return null;
  if (typeof raw.content_hash !== "string" || !HASH.test(raw.content_hash)) return null;
  const reasons = codeList(raw.reasons, CODE);
  if (!reasons || !Array.isArray(raw.items) || raw.items.length > 100) return null;
  const items: OpportunityReviewItem[] = [];
  for (const entry of raw.items) {
    const item = parseItem(entry);
    if (!item) return null;
    items.push(item);
  }
  if (raw.returned !== items.length) return null;
  if (raw.state === "AVAILABLE" && items.length === 0) return null;
  if (raw.state === "UNAVAILABLE" && items.length > 0) return null;
  return {
    state: raw.state, as_of: raw.as_of, limit: raw.limit, returned: raw.returned, truncated: raw.truncated,
    ordering: raw.ordering, items, reasons, claim: raw.claim, schema_version: raw.schema_version, content_hash: raw.content_hash,
  };
}

/** Plain-English label for a missing-evidence code; unknown codes cannot reach here (the parser rejects them). */
export function missingEvidenceChip(code: MissingEvidenceCode): { gate: string | null; label: string } {
  return MISSING_EVIDENCE_LABELS[code];
}

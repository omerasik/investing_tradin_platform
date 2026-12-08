/**
 * Validated parser for the server's ``PitEvidenceCoveragePage`` (``pit-evidence-coverage-v1``).
 *
 * A coverage description, never a readiness verdict: ``PRESENT`` only means rows exist at or before
 * ``as_of``. The parser fails closed (returns ``null``) on any unknown or missing key, any forbidden
 * rank/score/return/size/order/side/ready key at any depth, any broken fixed marker, and any
 * family row whose status contradicts its times, counts or staleness assessment. Nothing is
 * defaulted or repaired; ``UNASSESSED`` staleness is shown as-is (no threshold is ever assumed).
 */

export const PIT_COVERAGE_BANNER = "Coverage description only — not a readiness verdict, not a recommendation.";
export const PIT_COVERAGE_LIMIT = 50;

export const PIT_FORBIDDEN_KEYS: ReadonlySet<string> = new Set([
  "rank", "score", "expected_return", "size", "order", "buy", "sell", "ready",
]);

export const PIT_FAMILIES = ["FUNDAMENTALS_PIT", "MACRO_PIT", "SEC_EDGAR_FILINGS", "PRICE_CANDLES_DEVELOPMENT", "NEWS"] as const;
export type PitFamily = (typeof PIT_FAMILIES)[number];
export type PitStatus = "PRESENT" | "STALE" | "MISSING" | "UNAVAILABLE";
export type PitStaleness = "ASSESSED_FRESH" | "ASSESSED_STALE" | "UNASSESSED";

export type PitFamilyCoverage = {
  family: PitFamily;
  scope: "INSTRUMENT" | "GLOBAL";
  status: PitStatus;
  staleness_assessment: PitStaleness;
  latest_knowledge_time: string | null;
  latest_effective_time: string | null;
  row_count: number;
  row_count_capped: boolean;
  evidence_class: string;
  reasons: string[];
};
export type PitInstrumentCoverage = { instrument_id: string; families: PitFamilyCoverage[] };
export type PitEvidenceCoveragePage = {
  state: "AVAILABLE" | "UNAVAILABLE";
  as_of: string;
  limit: number;
  returned: number;
  truncated: boolean;
  row_cap: number;
  stale_after_seconds: Record<string, number>;
  ordering: "INSTRUMENT_ID_ASCENDING_NOT_A_PREFERENCE";
  instruments: PitInstrumentCoverage[];
  reasons: string[];
  claim: "COVERAGE_DESCRIPTION_NOT_READINESS";
  schema_version: "pit-evidence-coverage-v1";
  content_hash: string;
};

const PAGE_KEYS = [
  "state", "as_of", "limit", "returned", "truncated", "row_cap", "stale_after_seconds", "ordering", "instruments",
  "reasons", "claim", "schema_version", "content_hash",
] as const;
const FAMILY_KEYS = [
  "family", "scope", "status", "staleness_assessment", "latest_knowledge_time", "latest_effective_time", "row_count",
  "row_count_capped", "evidence_class", "reasons",
] as const;
const HASH = /^[0-9a-f]{64}$/;
const CODE = /^[A-Z][A-Z0-9_]{0,95}$/;
const INSTRUMENT_ID = /^[A-Za-z0-9][A-Za-z0-9:_.\-/]{0,63}$/;

type Obj = Record<string, unknown>;

function isObj(value: unknown): value is Obj {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

export function hasForbiddenPitKey(value: unknown): boolean {
  if (Array.isArray(value)) return value.some(hasForbiddenPitKey);
  if (!isObj(value)) return false;
  return Object.entries(value).some(([key, inner]) => PIT_FORBIDDEN_KEYS.has(key.toLowerCase()) || hasForbiddenPitKey(inner));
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

function codeList(value: unknown): string[] | null {
  if (!Array.isArray(value) || value.length > 64) return null;
  return value.every((entry) => typeof entry === "string" && CODE.test(entry)) ? (value as string[]) : null;
}

function parseFamily(raw: unknown, expected: PitFamily): PitFamilyCoverage | null {
  if (!isObj(raw) || !exactKeys(raw, FAMILY_KEYS) || raw.family !== expected) return null;
  const scope = expected === "MACRO_PIT" ? "GLOBAL" : "INSTRUMENT";
  if (raw.scope !== scope) return null;
  const status = raw.status;
  if (status !== "PRESENT" && status !== "STALE" && status !== "MISSING" && status !== "UNAVAILABLE") return null;
  const staleness = raw.staleness_assessment;
  if (staleness !== "ASSESSED_FRESH" && staleness !== "ASSESSED_STALE" && staleness !== "UNASSESSED") return null;
  const reasons = codeList(raw.reasons);
  if (!reasons) return null;
  if (raw.latest_knowledge_time !== null && !isInstant(raw.latest_knowledge_time)) return null;
  if (raw.latest_effective_time !== null && !isInstant(raw.latest_effective_time)) return null;
  if (!isCount(raw.row_count) || typeof raw.row_count_capped !== "boolean") return null;
  if (typeof raw.evidence_class !== "string" || raw.evidence_class.length === 0 || raw.evidence_class.length > 128) return null;
  const absent = status === "MISSING" || status === "UNAVAILABLE";
  if (absent) {
    if (raw.latest_knowledge_time !== null || raw.latest_effective_time !== null || raw.row_count !== 0 || raw.row_count_capped) return null;
    if (staleness !== "UNASSESSED") return null;
    if (status === "UNAVAILABLE" && reasons.length === 0) return null;
  } else {
    if (raw.latest_knowledge_time === null || raw.row_count < 1) return null;
    if (status === "STALE" && staleness !== "ASSESSED_STALE") return null;
    if (status === "PRESENT" && staleness === "ASSESSED_STALE") return null;
  }
  return {
    family: expected, scope, status, staleness_assessment: staleness,
    latest_knowledge_time: raw.latest_knowledge_time, latest_effective_time: raw.latest_effective_time,
    row_count: raw.row_count, row_count_capped: raw.row_count_capped, evidence_class: raw.evidence_class, reasons,
  };
}

function parseInstrument(raw: unknown, assessedFamilies: ReadonlySet<string>): PitInstrumentCoverage | null {
  if (!isObj(raw) || !exactKeys(raw, ["instrument_id", "families"])) return null;
  if (typeof raw.instrument_id !== "string" || !INSTRUMENT_ID.test(raw.instrument_id)) return null;
  if (!Array.isArray(raw.families) || raw.families.length !== PIT_FAMILIES.length) return null;
  const families: PitFamilyCoverage[] = [];
  for (const [index, family] of PIT_FAMILIES.entries()) {
    const parsed = parseFamily(raw.families[index], family);
    if (!parsed) return null;
    // No threshold was supplied for this family, so a staleness assessment would be invented.
    if (!assessedFamilies.has(family) && parsed.staleness_assessment !== "UNASSESSED") return null;
    families.push(parsed);
  }
  return { instrument_id: raw.instrument_id, families };
}

/** Returns the validated page, or ``null`` on any shape mismatch, forbidden key, or contradiction. */
export function parsePitEvidenceCoverage(raw: unknown): PitEvidenceCoveragePage | null {
  if (!isObj(raw) || hasForbiddenPitKey(raw) || !exactKeys(raw, PAGE_KEYS)) return null;
  if (raw.state !== "AVAILABLE" && raw.state !== "UNAVAILABLE") return null;
  if (!isInstant(raw.as_of)) return null;
  if (!isCount(raw.limit) || raw.limit < 1 || raw.limit > 100 || !isCount(raw.returned)) return null;
  if (typeof raw.truncated !== "boolean" || !isCount(raw.row_cap) || raw.row_cap < 1) return null;
  if (raw.ordering !== "INSTRUMENT_ID_ASCENDING_NOT_A_PREFERENCE") return null;
  if (raw.claim !== "COVERAGE_DESCRIPTION_NOT_READINESS") return null;
  if (raw.schema_version !== "pit-evidence-coverage-v1") return null;
  if (typeof raw.content_hash !== "string" || !HASH.test(raw.content_hash)) return null;
  const reasons = codeList(raw.reasons);
  if (!reasons || !Array.isArray(raw.instruments) || raw.instruments.length > 100) return null;
  if (!isObj(raw.stale_after_seconds)) return null;
  const thresholds: Record<string, number> = {};
  for (const [family, seconds] of Object.entries(raw.stale_after_seconds)) {
    if (!(PIT_FAMILIES as readonly string[]).includes(family) || !isCount(seconds) || seconds < 1) return null;
    thresholds[family] = seconds;
  }
  const assessed = new Set(Object.keys(thresholds));
  const instruments: PitInstrumentCoverage[] = [];
  for (const entry of raw.instruments) {
    const parsed = parseInstrument(entry, assessed);
    if (!parsed) return null;
    instruments.push(parsed);
  }
  if (raw.returned !== instruments.length) return null;
  if (raw.state === "AVAILABLE" && instruments.length === 0) return null;
  if (raw.state === "UNAVAILABLE" && instruments.length > 0) return null;
  return {
    state: raw.state, as_of: raw.as_of, limit: raw.limit, returned: raw.returned, truncated: raw.truncated,
    row_cap: raw.row_cap, stale_after_seconds: thresholds, ordering: raw.ordering, instruments, reasons,
    claim: raw.claim, schema_version: raw.schema_version, content_hash: raw.content_hash,
  };
}

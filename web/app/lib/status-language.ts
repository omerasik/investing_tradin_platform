/**
 * UX-1: one translation from canonical machine states to reader language. Presentation only:
 * the canonical code is always kept next to the translation (visible or in technical detail),
 * nothing here decides anything, and an unrecognised code is shown as-is with a neutral tone
 * rather than being guessed into a friendlier meaning.
 *
 * Kinds keep apart what the user must be able to tell apart: data that is not there
 * (unavailable), an operation that failed (error), something waiting on an owner decision or
 * authorization (blocked), data that is old (stale) and a valid answer that happens to be empty.
 */
export type Tone = "positive" | "negative" | "warning" | "blocked" | "neutral" | "accent";

export type StatusKind = "ok" | "unavailable" | "error" | "blocked" | "stale" | "empty" | "attention" | "unknown";

export type StatusMeaning = { label: string; tone: Tone; kind: StatusKind };

const MEANINGS: Record<string, StatusMeaning> = {
  AVAILABLE: { label: "Available", tone: "positive", kind: "ok" },
  HEALTHY: { label: "Healthy", tone: "positive", kind: "ok" },
  PASS: { label: "Passed", tone: "positive", kind: "ok" },
  PASSED: { label: "Passed", tone: "positive", kind: "ok" },
  READY: { label: "Ready", tone: "positive", kind: "ok" },
  APPROVED: { label: "Approved", tone: "positive", kind: "ok" },
  RECONCILED: { label: "Reconciled", tone: "positive", kind: "ok" },
  VALIDATED: { label: "Validated", tone: "positive", kind: "ok" },
  // The API reports configuration here, not a connectivity probe, so the label must not claim a connection.
  POSTGRES_CONFIGURED: { label: "PostgreSQL configured", tone: "positive", kind: "ok" },
  ACTIVE: { label: "Active", tone: "positive", kind: "ok" },
  CURRENT: { label: "Current", tone: "positive", kind: "ok" },

  UNAVAILABLE: { label: "Not available", tone: "neutral", kind: "unavailable" },
  NOT_CONFIGURED: { label: "Not configured", tone: "neutral", kind: "unavailable" },
  DISABLED: { label: "Disabled", tone: "neutral", kind: "unavailable" },
  EMPTY: { label: "No records", tone: "neutral", kind: "empty" },

  ERROR: { label: "Error", tone: "negative", kind: "error" },
  FAILED: { label: "Failed", tone: "negative", kind: "error" },
  FAIL: { label: "Failed", tone: "negative", kind: "error" },
  REJECTED: { label: "Rejected", tone: "negative", kind: "error" },
  BLOCKING: { label: "Blocking issue", tone: "negative", kind: "error" },
  CONFLICT: { label: "Conflicting evidence", tone: "negative", kind: "error" },

  BLOCKED: { label: "Blocked", tone: "blocked", kind: "blocked" },
  EXTERNAL_BLOCKED: { label: "Awaiting authorization", tone: "blocked", kind: "blocked" },
  OWNER_GATED: { label: "Awaiting owner decision", tone: "blocked", kind: "blocked" },

  STALE: { label: "Stale", tone: "warning", kind: "stale" },
  OVERDUE: { label: "Overdue", tone: "warning", kind: "stale" },
  DUE: { label: "Due", tone: "warning", kind: "attention" },
  WITHDRAWN: { label: "Withdrawn", tone: "negative", kind: "attention" },
  DELISTED: { label: "Delisted", tone: "neutral", kind: "unavailable" },
  RESEARCH_ONLY: { label: "Research only", tone: "neutral", kind: "unknown" },
  RETIRED: { label: "Retired", tone: "neutral", kind: "unavailable" },
  REVIEW_REQUIRED: { label: "Needs review", tone: "warning", kind: "attention" },
  WARN: { label: "Warning", tone: "warning", kind: "attention" },
  SUSPECT: { label: "Suspect", tone: "warning", kind: "attention" },
  DEGRADE_CONFIDENCE: { label: "Reduced confidence", tone: "warning", kind: "attention" },
  ASSUMED: { label: "Assumed", tone: "warning", kind: "attention" },
  SQLITE_NON_PRODUCTION: { label: "Non-production database", tone: "warning", kind: "attention" },
};

/** The reader-facing meaning of a canonical state. Unknown codes keep their exact text. */
export function statusMeaning(status: string | null | undefined): StatusMeaning & { code: string } {
  const code = (status ?? "UNAVAILABLE").trim().toUpperCase() || "UNAVAILABLE";
  const known = MEANINGS[code];
  if (known) return { ...known, code };
  if (/^BLOCK_/.test(code) || code === "GLOBAL_BLOCK") return { label: "Blocked by data quality", tone: "negative", kind: "error", code };
  return { label: code, tone: "neutral", kind: "unknown", code };
}

/** A canonical capability state summarised for the Command Center: which kinds need the reader. */
export function needsAttention(status: string | null | undefined): boolean {
  const { kind } = statusMeaning(status);
  return kind === "error" || kind === "stale" || kind === "attention";
}

/** Abbreviations that keep their capitals when a code is written as words. */
const ABBREVIATIONS = new Set(["ETF", "FX", "US", "USD", "UTC", "ISIN", "CUSIP", "MIC", "SEC"]);

/**
 * A recorded code written as words: "COMMON_STOCK" becomes "Common stock". Only the form changes,
 * never the meaning; the caller keeps the exact code in a tooltip or in technical detail.
 */
export function codeWords(code: string): string {
  if (!/^[A-Za-z][A-Za-z0-9]*([_][A-Za-z0-9]+)*$/.test(code)) return code;
  const words = code.split("_").map((word) => ABBREVIATIONS.has(word.toUpperCase()) ? word.toUpperCase() : word.toLowerCase());
  return words.map((word, index) => index === 0 ? word.charAt(0).toUpperCase() + word.slice(1) : word).join(" ");
}

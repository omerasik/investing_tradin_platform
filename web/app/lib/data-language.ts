/**
 * The recorded codes of the data pages in plain words. Presentation only: the page keeps the exact code in a
 * tooltip, and a code that is not listed is shown as recorded, never given a new meaning.
 */
export type Words = { label: string; meaning: string };

/** The most a source's timestamps can prove. A ceiling, not a verdict on any dataset. */
const TIMING: Record<string, Words> = {
  T0_SYNTHETIC: { label: "Generated", meaning: "Made up to test the software." },
  T1_RETROSPECTIVE: { label: "Past values only", meaning: "Downloaded afterwards. When each value could first be known is not proven." },
  T2_EVENT_TIME: { label: "Time of the trade", meaning: "The exchange's own time is known, but not when the record was published." },
  T3_PUBLICATION_TIME: { label: "Time of publication", meaning: "When the source published each value is known." },
  T4_FIRST_PARTY_CAPTURE: { label: "Time of arrival here", meaning: "This platform wrote down when each message arrived, so nothing can be used earlier than it was known." },
  NO_TIMING_AUTHORITY: { label: "Nothing yet", meaning: "No rule for its timestamps is approved." },
};

export function timingWords(code: string): Words {
  return TIMING[code] ?? { label: code, meaning: "" };
}

const TIMING_REASONS: Record<string, string> = {
  bybit_v5_rest_effective_at_is_a_computed_bar_close_assumption_not_a_published_availability:
    "The time a bar became available is assumed from its close, not published by the exchange.",
  t2_timing_contract_withheld_until_publication_lag_is_declared: "It waits until someone states how long after a trade the file is published.",
};

export function timingReason(code: string): string {
  return TIMING_REASONS[code] ?? code.replaceAll("_", " ");
}

/** The delay between a trade and its publication, as the source's record states it. */
export function lagWords(code: string): string {
  if (code === "NOT_APPLICABLE") return "Not needed";
  const owner = /^UNSET_PENDING_OWNER_DECISION(?:_OR_(\d+))?$/.exec(code);
  return owner ? `Waiting for the owner's decision${owner[1] ? ` (OR-${owner[1]})` : ""}` : code;
}

const CHECKS: Record<string, string> = {
  MISSING_EXPECTED_FUNDING_EVENTS: "Expected funding payments are missing",
  DUPLICATE_FUNDING_SETTLEMENT: "A funding payment is recorded twice",
  FUNDING_RATE_OUTSIDE_CONVENTION_BOUNDS: "A funding rate is outside its usual limits",
  NON_POSITIVE_REFERENCE_PRICE: "A reference price is zero or negative",
  MISSING_EXPECTED_SESSIONS: "Expected trading days are missing",
  NON_POSITIVE_SETTLEMENT: "A settlement price is zero or negative",
  NEGATIVE_OPEN_INTEREST: "Open interest is negative",
  OPEN_INTEREST_UNIT_INCONSISTENCY: "Open interest changes its unit",
  SETTLEMENT_FINALITY_REGRESSION: "A final settlement became provisional again",
  MISSING_BARS: "Price bars are missing",
  DUPLICATE_BARS: "A price bar is recorded twice",
  TIMESTAMP_REGRESSION: "Times are out of order",
  IMPOSSIBLE_OHLC: "A bar has impossible prices",
  INVALID_VOLUME: "A volume is not valid",
  STALE_OBSERVATIONS: "The newest data is too old",
  GAPS: "The data has gaps",
  CORPORATE_ACTION_MISMATCH: "A split or dividend does not fit the prices",
  PROVIDER_DISAGREEMENT: "Two sources disagree",
  TIMEZONE_SESSION_MISMATCH: "Times do not fit the trading hours",
  INCOMPLETE_DATASET: "The dataset is incomplete",
};

export function checkWords(code: string): string {
  return CHECKS[code] ?? code;
}

/** What a check does to later research. The order is from harmless to a full stop. */
export const HEALTH_ACTIONS: { code: string; label: string; meaning: string }[] = [
  { code: "INFO", label: "Noted", meaning: "Nothing is stopped." },
  { code: "WARN", label: "Warning", meaning: "Nothing is stopped, but look at it." },
  { code: "DEGRADE_CONFIDENCE", label: "Less confidence", meaning: "Signals on this data count for less." },
  { code: "BLOCK_INSTRUMENT", label: "Stops the instrument", meaning: "This instrument cannot be used until the data is repaired." },
  { code: "BLOCK_STRATEGY", label: "Stops the strategy", meaning: "Strategies on this data cannot continue until it is repaired." },
  { code: "BLOCK_ASSET_CLASS", label: "Stops the asset class", meaning: "Nothing in this asset class can continue until the data is repaired." },
  { code: "GLOBAL_BLOCK", label: "Stops everything", meaning: "No research can continue until the data is repaired." },
];

export function actionWords(code: string): Words {
  return HEALTH_ACTIONS.find((action) => action.code === code) ?? { label: code, meaning: "" };
}

const CAPTURE: Record<string, string> = {
  OPERATOR_BOUNDED_STOP: "Planned stop", OPERATOR_INTERRUPT: "Stopped by hand", UTC_DAY_ROLLOVER: "End of the day",
  CONNECTION_LOST: "Connection lost", PEER_CLOSED: "Closed by the exchange", CLOCK_DISCONTINUITY: "The clock jumped",
  CONTRACT_VIOLATION: "Unexpected message", RECORDER_FAILURE: "The recorder failed", DISK_BUDGET_STOP: "Disk limit reached",
  CONNECTION_LOSS: "Connection lost", PARTITION_ROLLOVER: "Change of file", SESSION_BOUNDARY: "Between two sessions",
};

/** Why a recording ended, or why an interval is not covered. */
export function captureWords(code: string): string {
  return CAPTURE[code] ?? code;
}

/** Groups of calculated inputs, in the server's own list. */
export const FEATURE_FAMILIES: { code: string; label: string }[] = [
  { code: "PRICE_RETURNS", label: "Returns" },
  { code: "TREND", label: "Trend" },
  { code: "MOMENTUM", label: "Momentum" },
  { code: "VOLATILITY", label: "Volatility" },
  { code: "LIQUIDITY", label: "Liquidity" },
  { code: "FUNDAMENTAL", label: "Company numbers" },
  { code: "MACRO", label: "Economy" },
  { code: "DERIVATIVES", label: "Futures and funding" },
];

export function familyWords(code: string): string {
  return FEATURE_FAMILIES.find((family) => family.code === code)?.label ?? code;
}

/** What a calculation does with a value it cannot use. A free text rule is shown as recorded. */
export function ruleWords(rule: string): string {
  if (rule === "reject") return "The calculation is refused";
  if (rule === "reject_future_knowledge") return "Values that became known later are refused";
  return rule.replaceAll("_", " ");
}

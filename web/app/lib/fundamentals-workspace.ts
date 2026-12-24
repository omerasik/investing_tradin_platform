/**
 * Company fundamentals workspace: pure contract helpers for the read-only view.
 *
 * Nothing here computes a financial value. Every figure is the backend's exact decimal text, produced by the
 * pinned ``fundamentals_ratio_engine_v1`` (ratios) and its own line-item resolution (statement history). The
 * frontend validates the contract, arranges periods into matrices and places pixels; ``plotNumber`` (shared with the
 * performance workspace) is the only numeric conversion, used for sparkline placement, and a value it cannot
 * convert is left out and counted, never drawn as zero.
 */

export type FundState = "AVAILABLE" | "UNAVAILABLE";
export type Basis = "annual" | "quarterly";

export type FundLineItem = {
  line_item: string;
  statement: string;
  flow: boolean;
  state: FundState;
  reason: string | null;
  concept?: string;
  value?: string;
  unit?: string;
  currency?: string | null;
  filing_id?: string;
  form_type?: string;
  revision?: number;
  period_end?: string;
  fiscal_year?: number;
  fiscal_period?: string;
  accepted_at?: string;
  research_available_at?: string;
  ingested_at?: string;
  agreeing_concepts?: string[];
  fact_count?: number;
};

export type FundRatio = {
  ratio_id: string;
  state: FundState;
  value: string | null;
  unit: string;
  display: "percent" | "multiple" | "currency" | "currency_per_share";
  currency: string | null;
  origin: "PUBLISHED" | "CALCULATED";
  reasons: string[];
  limitations: string[];
  evidence_tier: string;
  input_filings: string[];
  result_hash: string;
};

export type FundRevision = { filing_id: string; form_type: string; revision: number; research_available_at: string };

export type FundPeriod = {
  period_end: string;
  period_start: string;
  duration_class: "ANNUAL" | "QUARTER";
  fiscal_year: number;
  fiscal_period: string;
  currencies: string[];
  visible_revisions: FundRevision[];
  restated: boolean;
  line_items: FundLineItem[];
  ratios: FundRatio[];
  available_ratio_count: number;
  evidence_tier: string;
  set_hash: string;
};

export type FundFiling = {
  filing_id: string;
  form_type: string;
  revision: number;
  fiscal_year: number;
  fiscal_period: string;
  period_start: string;
  period_end: string;
  filing_at: string;
  accepted_at: string;
  research_available_at: string;
  ingested_at: string;
  availability_policy_version: string;
  provenance_uri: string;
  raw_payload_sha256: string;
  source_class: string;
  provider: string;
  terms_version: string;
  authorization_reference: string;
  fact_count: number;
};

export type FundMarket = {
  state: string;
  reason?: string | null;
  note?: string;
  detail?: string[];
  price?: string;
  currency?: string;
  adjustment?: string;
  price_basis?: string;
  bar_open_at?: string;
  observed_at?: string;
  ingested_at?: string;
  source?: Record<string, string>;
  raw_payload_sha256?: string;
  content_sha256?: string;
  selection_hash?: string;
  policy_version?: string;
  max_staleness_days?: number;
  split_event_dates?: string[];
  assumptions?: string[];
};

export type FundamentalsView = {
  schema_version: "fundamentals-workspace-view-v1";
  state: FundState;
  reason: string | null;
  instrument_id: string;
  symbol: string | null;
  asset_class: string | null;
  synthetic_demo: boolean;
  as_of: string;
  evidence_classification: string;
  calculation_version: string;
  concept_map_version: string;
  coverage: Record<string, unknown>;
  filings: FundFiling[];
  periods: { annual: FundPeriod[]; quarterly: FundPeriod[] };
  ratio_groups: Record<string, string[]>;
  definitions: Record<string, { formula: string; origin: string; annual_only: boolean; needs_market: boolean; notes: string[] }>;
  market: FundMarket;
  truncated: { filings: boolean; periods: boolean };
  limitations: string[];
  content_hash: string;
};

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const STATES = new Set(["AVAILABLE", "UNAVAILABLE"]);
const DECIMAL = /^[+-]?\d+(?:\.\d+)?$/;

function validPeriod(period: unknown): boolean {
  if (!isRecord(period) || !Array.isArray(period.line_items) || !Array.isArray(period.ratios)) return false;
  const ok = (rows: unknown[], needsValue: boolean) => rows.every((row) => {
    if (!isRecord(row) || typeof row.state !== "string" || !STATES.has(row.state)) return false;
    // An AVAILABLE figure must carry an exact decimal; an UNAVAILABLE one must not carry any value.
    if (row.state === "AVAILABLE") return typeof row.value === "string" && DECIMAL.test(row.value);
    return !needsValue || row.value === null || row.value === undefined;
  });
  return ok(period.line_items, true) && ok(period.ratios, true) && typeof period.period_end === "string";
}

/** A body that breaks the contract is refused, never partially shown. */
export function validateFundamentalsView(body: unknown): { ok: true; view: FundamentalsView } | { ok: false; reason: string } {
  if (!isRecord(body)) return { ok: false, reason: "FUNDAMENTALS_BODY_NOT_AN_OBJECT" };
  if (body.schema_version !== "fundamentals-workspace-view-v1") return { ok: false, reason: "FUNDAMENTALS_SCHEMA_VERSION_UNSUPPORTED" };
  if (typeof body.state !== "string" || !STATES.has(body.state)) return { ok: false, reason: "FUNDAMENTALS_STATE_INVALID" };
  if (!isRecord(body.periods) || !Array.isArray(body.periods.annual) || !Array.isArray(body.periods.quarterly)) {
    return { ok: false, reason: "FUNDAMENTALS_PERIODS_MISSING" };
  }
  for (const key of ["coverage", "definitions", "market", "ratio_groups", "truncated"]) {
    if (!isRecord(body[key])) return { ok: false, reason: `FUNDAMENTALS_${key.toUpperCase()}_MISSING` };
  }
  if (!Array.isArray(body.filings) || !Array.isArray(body.limitations) || typeof body.evidence_classification !== "string") {
    return { ok: false, reason: "FUNDAMENTALS_NOTES_MISSING" };
  }
  if (body.state === "UNAVAILABLE" && (body.periods.annual.length > 0 || body.periods.quarterly.length > 0)) {
    return { ok: false, reason: "FUNDAMENTALS_UNAVAILABLE_WITH_PERIODS" };
  }
  if (![...body.periods.annual, ...body.periods.quarterly].every(validPeriod)) return { ok: false, reason: "FUNDAMENTALS_PERIOD_INVALID" };
  const market = body.market as Record<string, unknown>;
  if (market.state !== "AVAILABLE") {
    // Without admitted market evidence no valuation ratio may carry a value.
    const valuation = (body.ratio_groups as Record<string, string[]>).valuation ?? [];
    const priced = [...body.periods.annual, ...body.periods.quarterly].some((period) => (period as FundPeriod).ratios
      .some((ratio) => valuation.includes(ratio.ratio_id) && ratio.state === "AVAILABLE"));
    if (priced) return { ok: false, reason: "FUNDAMENTALS_VALUATION_WITHOUT_MARKET_EVIDENCE" };
  }
  if (market.state === "AVAILABLE") {
    // A shown price must be a positive exact decimal that carries its full provenance.
    const price = market.price;
    const complete = typeof price === "string" && DECIMAL.test(price) && Number(price) > 0
      && ["currency", "observed_at", "ingested_at", "raw_payload_sha256", "content_sha256"].every((k) => typeof market[k] === "string" && market[k] !== "")
      && isRecord(market.source) && Array.isArray(market.assumptions);
    if (!complete) return { ok: false, reason: "FUNDAMENTALS_MARKET_EVIDENCE_INCOMPLETE" };
  }
  return { ok: true, view: body as unknown as FundamentalsView };
}

// ---- query handling -------------------------------------------------------------------------------------------

type Raw = Record<string, string | string[] | undefined>;
const first = (raw: Raw, name: string): string | undefined => (Array.isArray(raw[name]) ? (raw[name] as string[])[0] : (raw[name] as string | undefined));

export type FundamentalsQuery = { basis: Basis; asOfDay: string | null; notices: string[] };

function realDay(day: string): boolean {
  const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day);
  if (!match) return false;
  const stamp = Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]));
  return new Date(stamp).toISOString().slice(0, 10) === day;
}

/** ``basis`` defaults to annual (a view choice); ``as_of`` has no default here: absent means "now" on the server. */
export function parseFundamentalsQuery(raw: Raw): FundamentalsQuery {
  const notices: string[] = [];
  const basisRaw = first(raw, "basis");
  const basis: Basis = basisRaw === "quarterly" ? "quarterly" : "annual";
  if (basisRaw !== undefined && basisRaw !== "annual" && basisRaw !== "quarterly") notices.push("Ignored unknown basis; showing annual periods.");
  const asOfRaw = first(raw, "as_of");
  let asOfDay: string | null = null;
  if (asOfRaw) {
    if (realDay(asOfRaw)) asOfDay = asOfRaw;
    else notices.push("Ignored invalid as-of date (use YYYY-MM-DD).");
  }
  return { basis, asOfDay, notices };
}

/** A calendar day means the end of that UTC day: what the platform could know by then. */
export function asOfInstant(day: string | null): string | null {
  return day === null ? null : `${day}T23:59:59Z`;
}

export function fundamentalsBackendQuery(asOfDay: string | null): string {
  const instant = asOfInstant(asOfDay);
  return instant === null ? "" : new URLSearchParams({ as_of: instant }).toString();
}

export function fundamentalsHref(instrumentId: string, query: { basis?: Basis; asOfDay?: string | null }): string {
  const params = new URLSearchParams();
  if (query.basis === "quarterly") params.set("basis", "quarterly");
  if (query.asOfDay) params.set("as_of", query.asOfDay);
  const suffix = params.toString();
  return `/instruments/${encodeURIComponent(instrumentId)}/fundamentals${suffix ? `?${suffix}` : ""}`;
}

// ---- presentation helpers (labels and arrangement only) ------------------------------------------------------

export const RATIO_LABELS: Record<string, string> = {
  revenue_growth_yoy: "Revenue growth (YoY)", net_income_growth_yoy: "Net income growth (YoY)",
  gross_margin: "Gross margin", operating_margin: "Operating margin", net_margin: "Net margin",
  roe_annual_ending_equity: "Return on equity", roic_annual_ending_capital: "Return on invested capital",
  eps_diluted_reported: "Diluted EPS (reported)", net_income_per_basic_share_calculated: "Net income per basic share",
  pe_annual: "Price / earnings", ps_annual: "Price / sales", pb_annual: "Price / book", ev_ebitda_annual: "EV / EBITDA",
  current_ratio: "Current ratio", quick_ratio: "Quick ratio", long_term_debt_to_equity: "Long-term debt / equity",
  interest_coverage: "Interest coverage", operating_cash_flow: "Operating cash flow", free_cash_flow: "Free cash flow",
};

export const GROUP_LABELS: Record<string, string> = {
  growth: "Growth", profitability: "Profitability and margins", per_share: "Per share",
  valuation: "Valuation", balance_sheet: "Balance sheet: liquidity and leverage", cash_flow: "Cash flow",
};

export const LINE_ITEM_LABELS: Record<string, string> = {
  REVENUE: "Revenue", COST_OF_REVENUE: "Cost of revenue", GROSS_PROFIT: "Gross profit", OPERATING_INCOME: "Operating income", PRETAX_INCOME: "Pre-tax income",
  INCOME_TAX_EXPENSE: "Income tax expense", INTEREST_EXPENSE: "Interest expense", NET_INCOME: "Net income",
  EPS_DILUTED: "Diluted EPS", WEIGHTED_SHARES_BASIC: "Weighted basic shares", WEIGHTED_SHARES_DILUTED: "Weighted diluted shares",
  CURRENT_ASSETS: "Current assets", CASH: "Cash and equivalents", SHORT_TERM_INVESTMENTS: "Short-term investments",
  RECEIVABLES: "Receivables", CURRENT_LIABILITIES: "Current liabilities", LONG_TERM_DEBT: "Long-term debt (incl. current)",
  LONG_TERM_DEBT_NONCURRENT: "Long-term debt, due after a year", LONG_TERM_DEBT_CURRENT: "Long-term debt, due within a year",
  SHORT_TERM_BORROWINGS: "Short-term borrowings", FINANCE_LEASE_LIABILITY: "Finance lease liability",
  MINORITY_INTEREST: "Minority interest", PREFERRED_EQUITY: "Preferred equity", EQUITY: "Stockholders' equity",
  OPERATING_CASH_FLOW: "Operating cash flow", CAPEX: "Capital expenditure", PRODUCTIVE_ASSET_PURCHASES: "Capital expenditure incl. software and intangibles", DEPRECIATION_AMORTIZATION: "Depreciation and amortisation",
  SHARES_OUTSTANDING: "Shares outstanding",
};

export const STATEMENT_LABELS: Record<string, string> = {
  INCOME_STATEMENT: "Income statement", BALANCE_SHEET: "Balance sheet", CASH_FLOW: "Cash flow statement", OTHER: "Other reported items",
};
export const STATEMENT_ORDER = ["INCOME_STATEMENT", "BALANCE_SHEET", "CASH_FLOW", "OTHER"] as const;

/** How the engine calculated a line the company did not report itself. Keys are the engine's limitation codes. */
export const SUBSTITUTE_TEXT: Record<string, string> = {
  GROSS_PROFIT_CALCULATED_AS_REVENUE_MINUS_COST_OF_REVENUE: "Gross profit is revenue minus cost of revenue.",
  LONG_TERM_DEBT_CALCULATED_AS_NONCURRENT_PLUS_CURRENT_PORTION: "Long-term debt is the part due after a year plus the part due within a year.",
  CAPEX_INCLUDES_SOFTWARE_AND_OTHER_INTANGIBLE_ASSETS: "Capital expenditure also includes software and other intangible assets.",
};
export function substitutesIn(codes: string[] | undefined): string[] {
  return Object.keys(SUBSTITUTE_TEXT).filter((code) => codes?.includes(code));
}

const REASON_TEXT: Record<string, string> = {
  INPUT_MISSING: "Not reported in the filings on record",
  CONFLICTING_FACTS: "Admitted facts disagree",
  UNIT_INVALID: "Unit not accepted", CURRENCY_UNKNOWN: "Currency not stated", CURRENCY_MISMATCH: "Inputs use different currencies",
  STATEMENT_TYPE_MISMATCH: "Reported under an unexpected statement", VALUE_NOT_FINITE: "Value not finite",
  VALUE_OUT_OF_RANGE: "Value out of range", SIGN_CONVENTION_VIOLATED: "Sign convention violated",
  PERIOD_DURATION_UNSUPPORTED: "Period length not supported", ANNUAL_PERIOD_REQUIRED: "Annual periods only",
  PRIOR_PERIOD_MISSING: "No prior-year filing admitted", PRIOR_PERIOD_AMBIGUOUS: "Prior-year period is ambiguous",
  PERIOD_INCOMPATIBLE: "Inputs from incompatible periods", ZERO_DENOMINATOR: "Denominator is zero",
  NON_POSITIVE_DENOMINATOR: "Denominator is not positive", TAX_RATE_INVALID: "Tax rate outside 0 to 1",
  ARITHMETIC_INVALID: "Arithmetic not defined", EV_COMPONENT_MISSING: "Enterprise-value component not reported",
  MARKET_INPUT_MISSING: "No verified market price", MARKET_EVIDENCE_UNVERIFIED: "Market price evidence not verified",
  MARKET_CAPABILITY_MISSING: "Market source capability missing", MARKET_INPUT_NOT_ADMITTED: "Market price not admitted",
  MARKET_BINDING_MISMATCH: "Market price bound to another source", MARKET_INSTRUMENT_MISMATCH: "Market price is for another instrument",
  MARKET_DIGEST_INVALID: "Market price digest invalid", MARKET_PRICE_INVALID: "Market price invalid",
  MARKET_TIMESTAMP_INVALID: "Market price time invalid", MARKET_INPUT_FROM_THE_FUTURE: "Market price is from after the as-of date",
  MARKET_INPUT_NOT_YET_KNOWN: "Market price not yet known at the as-of date", MARKET_INPUT_STALE: "Market price too old",
  MARKET_ADJUSTMENT_INCOMPATIBLE: "Market price adjustment incompatible",
};

export function reasonText(code: string | null | undefined): string {
  if (!code) return "Unavailable";
  return REASON_TEXT[code] ?? code.toLowerCase().replace(/_/g, " ");
}

/** A short explanation of a view-level reason code. */
export function viewReasonText(code: string | null | undefined): string {
  if (!code) return "Unavailable";
  if (code === "NO_ADMITTED_FILINGS_VISIBLE_AT_AS_OF") return "No company filings are on record for this date.";
  if (code.startsWith("COMPANY_FUNDAMENTALS_NOT_APPLICABLE_TO_ASSET_CLASS")) return "Company fundamentals apply to equities only; this instrument has a different asset class.";
  if (code === "FILING_VOLUME_EXCEEDS_READ_BOUND" || code === "FACT_VOLUME_EXCEEDS_READ_BOUND") return "The filing history exceeds the bounded read; nothing partial is shown.";
  return reasonText(code);
}

const NO_PRICE_TEXT: Record<string, string> = {
  NO_RECORDED_PRICE_OF_THIS_SHARE: "The recorded prices do not include this share.",
  NO_COMPLETED_RAW_DAILY_BAR_VISIBLE_AT_AS_OF: "No recorded price was here yet on this date.",
  SHARE_PRICES_NOT_READABLE: "The recorded prices are missing, were changed, or their licence has ended. Record them again.",
  PROVIDER_CAPABILITY_BLOCKED: "The terms of the price provider have to be read again before its prices are used.",
};

/** Why there is no price to value the company with, and what that means for the ratios. */
export function noPriceText(reason: string | null | undefined): string {
  return `${(reason && NO_PRICE_TEXT[reason]) || "These ratios need a price that was known at the as-of date."} Without one they stay unavailable.`;
}

/** Periods (most recent first) of the chosen basis. */
export function periodsOf(view: FundamentalsView, basis: Basis): FundPeriod[] {
  return basis === "annual" ? view.periods.annual : view.periods.quarterly;
}

export function periodLabel(period: FundPeriod): string {
  return period.duration_class === "ANNUAL" ? `FY${period.fiscal_year}` : `${period.fiscal_period} ${period.fiscal_year}`;
}

export function lineItemsOf(period: FundPeriod, statement: string): FundLineItem[] {
  return period.line_items.filter((item) => item.statement === statement);
}

export type Cell<T> = { period: FundPeriod; item: T | undefined };

/** One matrix row: the same series across periods, in the periods' order. */
export function seriesOf<T>(periods: FundPeriod[], pick: (period: FundPeriod) => T | undefined): Cell<T>[] {
  return periods.map((period) => ({ period, item: pick(period) }));
}

export function distinctReasons(items: { state: FundState; reason?: string | null; reasons?: string[] }[]): Map<string, number> {
  const counts = new Map<string, number>();
  for (const item of items) {
    if (item.state === "AVAILABLE") continue;
    for (const code of item.reasons ?? (item.reason ? [item.reason] : [])) counts.set(code, (counts.get(code) ?? 0) + 1);
  }
  return counts;
}

export function classificationText(value: string): { label: string; tone: "ok" | "warning" | "blocked" } {
  if (value === "REAL_SOURCE_DECLARED") return { label: "Filings declare a public SEC source", tone: "ok" };
  if (value === "MIXED_SOURCES") return { label: "Mixed declared sources", tone: "warning" };
  if (value === "FIXTURE_OR_UNVERIFIED") return { label: "Fixture or unverified source: not real-company evidence", tone: "warning" };
  return { label: "No filings on record", tone: "blocked" };
}

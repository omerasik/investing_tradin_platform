/**
 * Stock screener and comparison: pure contract helpers for the read-only view.
 *
 * Nothing here computes a financial value or a score. Every figure is the backend's exact decimal text, which is the
 * fundamentals ratio engine's own result for the instrument's latest annual period. The frontend validates the
 * contract, builds query strings and arranges columns. A metric that is not AVAILABLE is shown as words with its
 * reasons and is never converted to a number, filled or ranked.
 */

export type ScreenerCellState = "AVAILABLE" | "UNAVAILABLE";
export type ScreenerRowState = "AVAILABLE" | "NOT_APPLICABLE" | "NO_ADMITTED_FILINGS" | "NO_ANNUAL_PERIOD" | "FUNDAMENTALS_UNAVAILABLE";

export type ScreenerMetricDef = { metric_id: string; label: string; group: string; group_label: string; display: "percent" | "multiple" | "currency" | "currency_per_share" };
export type ScreenerCell = { state: ScreenerCellState; value: string | null; unit: string | null; currency: string | null; reasons: string[]; origin: string | null; result_hash: string | null; substitutes?: string[] };
export type ScreenerRow = {
  instrument_id: string; symbol: string | null; asset_class: string | null; synthetic_demo: boolean;
  state: ScreenerRowState; reason: string | null;
  period: { period_end: string; fiscal_year: number; fiscal_period: string; currencies: string[]; restated: boolean; set_hash: string; valuation_binding: { state: string; reason: string | null } } | null;
  metrics: Record<string, ScreenerCell>;
  available_metric_count: number; metric_count: number;
  coverage: { filing_count: number; fact_count: number; providers: string[]; source_classes: string[]; evidence_classification: string } | null;
  freshness: { period_end: string; period_age_days: number; latest_research_available_at: string | null; latest_ingested_at: string | null; as_of: string } | null;
  market: { state: string | null; reason: string | null; currency: string | null; price_basis: string | null; bar_open_at: string | null; observed_at: string | null; source: Record<string, string> | null; content_sha256: string | null } | null;
  workspace_content_hash: string | null;
};
export type ScreenerView = {
  schema_version: "research-screener-v1"; state: "AVAILABLE" | "UNAVAILABLE"; reason: string | null; as_of: string;
  query: string | null; asset_class: string | null; filters: string[]; sort: string;
  universe_size: number; with_fundamentals: number; matched: number; excluded_unavailable: Record<string, number>; not_comparable: string[];
  page: { limit: number; offset: number; returned: number; has_more: boolean };
  metrics: ScreenerMetricDef[]; rows: ScreenerRow[]; limitations: string[]; content_hash: string;
};

export const FILTER_OPERATORS = ["gte", "lte", "gt", "lt", "eq"] as const;
export const OPERATOR_SYMBOL: Record<string, string> = { gte: "≥", lte: "≤", gt: ">", lt: "<", eq: "=" };
export const MAX_FILTERS = 6;
export const MAX_COMPARE = 5;
export const MAX_WATCHLIST = 25;
export const PAGE_SIZE = 25;
// The metric ids a filter may name; the backend re-validates against the engine's own catalogue and refuses anything else.
export const SCREENER_METRICS = new Set([
  "revenue_growth_yoy", "net_income_growth_yoy", "gross_margin", "operating_margin", "net_margin", "roe_annual_ending_equity",
  "roic_annual_ending_capital", "eps_diluted_reported", "net_income_per_basic_share_calculated", "pe_annual", "ps_annual",
  "pb_annual", "ev_ebitda_annual", "current_ratio", "quick_ratio", "long_term_debt_to_equity", "interest_coverage",
  "operating_cash_flow", "free_cash_flow",
]);
export const WATCHLIST_COOKIE = "tip-watchlist";
const ID = /^(?:[A-Za-z0-9_-]|\.(?!\.)|:){1,120}$/;
const DECIMAL = /^-?\d{1,15}(\.\d{1,12})?$/;
const SORT_KEY = /^[a-z_]{1,48}$/;

/** Which metrics the table shows. "key" is a short first look; the others are the engine's own metric groups. */
export const COLUMN_SETS = [
  { id: "key", label: "Key figures" }, { id: "growth", label: "Growth" }, { id: "profitability", label: "Profitability" },
  { id: "valuation", label: "Valuation" }, { id: "balance_sheet", label: "Debt and liquidity" }, { id: "cash_flow", label: "Cash flow" },
] as const;
export type ColumnSet = (typeof COLUMN_SETS)[number]["id"];
const KEY_METRICS = ["revenue_growth_yoy", "operating_margin", "roe_annual_ending_equity", "pe_annual", "long_term_debt_to_equity", "free_cash_flow"];

/** The columns of the chosen set, plus any metric the list is sorted or filtered by: a reason is never hidden. */
export function visibleMetrics(q: Pick<ScreenerQuery, "columns" | "sort" | "filters">, metrics: ScreenerMetricDef[]): ScreenerMetricDef[] {
  const inSet = q.columns === "key" ? metrics.filter((m) => KEY_METRICS.includes(m.metric_id)) : metrics.filter((m) => m.group === q.columns);
  const used = new Set([q.sort.split(":")[0], ...q.filters.map((f) => f.split(":")[0])]);
  return [...metrics.filter((m) => used.has(m.metric_id) && !inSet.includes(m)), ...inSet];
}

export type ScreenerQuery = {
  query: string; assetClass: "EQUITY" | "ETF" | ""; filters: string[]; sort: string; compare: string[];
  view: "universe" | "watchlist"; columns: ColumnSet; offset: number; asOfDay: string | null; notices: string[];
};

/** A real calendar day: the round trip refuses roll-overs such as 2026-02-30. */
function isRealDay(day: string): boolean {
  const t = Date.parse(`${day}T00:00:00Z`);
  return !Number.isNaN(t) && new Date(t).toISOString().slice(0, 10) === day;
}

const first = (v: string | string[] | undefined): string | undefined => (Array.isArray(v) ? v[0] : v);
const all = (v: string | string[] | undefined): string[] => (v === undefined ? [] : Array.isArray(v) ? v : [v]);

/** A filter text is valid only as metric:operator:decimal; anything else is dropped with a notice (never guessed). */
export function validFilter(text: string, metrics: Set<string>): boolean {
  const [metric, op, value, extra] = text.split(":");
  return extra === undefined && metrics.has(metric) && (FILTER_OPERATORS as readonly string[]).includes(op) && DECIMAL.test(value ?? "");
}

export function parseScreenerQuery(raw: Record<string, string | string[] | undefined>, knownMetrics: Set<string>): ScreenerQuery {
  const notices: string[] = [];
  const assetRaw = first(raw.asset_class) ?? "";
  const assetClass = assetRaw === "EQUITY" || assetRaw === "ETF" ? assetRaw : "";
  if (assetRaw && !assetClass) notices.push("Asset class must be EQUITY or ETF; ignored.");
  const filters: string[] = [];
  for (const f of all(raw.filter)) {
    if (filters.length >= MAX_FILTERS) { notices.push(`At most ${MAX_FILTERS} filters apply; the rest were ignored.`); break; }
    if (validFilter(f, knownMetrics)) filters.push(f); else notices.push(`Filter "${f.slice(0, 60)}" is not valid and was ignored.`);
  }
  const sortRaw = first(raw.sort) ?? "";
  const [key, dir, more] = sortRaw.split(":");
  let sort = "symbol:asc";
  if (sortRaw) {
    if (more === undefined && SORT_KEY.test(key) && (key === "symbol" || knownMetrics.has(key)) && (dir === undefined || dir === "asc" || dir === "desc")) sort = `${key}:${dir ?? (key === "symbol" ? "asc" : "desc")}`;
    else notices.push("Sort is not valid and was ignored.");
  }
  const compare = [...new Set((first(raw.compare) ?? "").split(",").filter(Boolean))].filter((id) => ID.test(id));
  if (compare.length > MAX_COMPARE) notices.push(`At most ${MAX_COMPARE} instruments can be compared; the rest were ignored.`);
  const columnsRaw = first(raw.columns) ?? "key";
  const offsetRaw = Number(first(raw.offset) ?? 0);
  const asOfRaw = first(raw.as_of_day) ?? "";
  const asOfDay = /^\d{4}-\d{2}-\d{2}$/.test(asOfRaw) && isRealDay(asOfRaw) ? asOfRaw : null;
  if (asOfRaw && !asOfDay) notices.push("As-of day must be YYYY-MM-DD; ignored.");
  return {
    query: (first(raw.query) ?? "").trim().slice(0, 160), assetClass, filters, sort,
    compare: compare.slice(0, MAX_COMPARE), view: first(raw.view) === "watchlist" ? "watchlist" : "universe",
    columns: COLUMN_SETS.find((set) => set.id === columnsRaw)?.id ?? "key",
    offset: Number.isInteger(offsetRaw) && offsetRaw >= 0 && offsetRaw <= 10_000 ? offsetRaw : 0, asOfDay, notices,
  };
}

/** Backend query: the as-of instant is the END of the chosen UTC day (both clocks), as the fundamentals workspace does. */
export function screenerBackendQuery(q: ScreenerQuery, ids: string[] = []): string {
  const p = new URLSearchParams();
  if (q.query) p.set("query", q.query);
  if (q.assetClass) p.set("asset_class", q.assetClass);
  for (const f of q.filters) p.append("filter", f);
  if (q.sort !== "symbol:asc") p.set("sort", q.sort);
  for (const id of ids) p.append("instrument_id", id);
  if (q.asOfDay) p.set("as_of", `${q.asOfDay}T23:59:59Z`);
  p.set("limit", String(ids.length > 0 ? 100 : PAGE_SIZE));
  if (ids.length === 0 && q.offset > 0) p.set("offset", String(q.offset));
  return p.toString();
}

/** A comparison is an explicit id set: the search box and asset-class filter must not remove members. */
export function compareQuery(q: ScreenerQuery): ScreenerQuery {
  return { ...q, query: "", assetClass: "", filters: [], sort: "symbol:asc", offset: 0 };
}

/** The watch list shows every starred company at its latest figures: conditions set on the screener do not follow. */
export function watchQuery(q: ScreenerQuery): ScreenerQuery {
  return { ...q, view: "watchlist", query: "", assetClass: "", filters: [], offset: 0, asOfDay: null, notices: [] };
}

/** Page URL carrying the UI state. The watch list is the same table on its own page. */
export function screenerHref(q: Partial<ScreenerQuery>): string {
  const p = new URLSearchParams();
  if (q.query) p.set("query", q.query);
  if (q.assetClass) p.set("asset_class", q.assetClass);
  for (const f of q.filters ?? []) p.append("filter", f);
  if (q.sort && q.sort !== "symbol:asc") p.set("sort", q.sort);
  if (q.compare?.length) p.set("compare", q.compare.join(","));
  if (q.columns && q.columns !== "key") p.set("columns", q.columns);
  if (q.asOfDay) p.set("as_of_day", q.asOfDay);
  if (q.offset) p.set("offset", String(q.offset));
  const s = p.toString();
  return `${q.view === "watchlist" ? "/watchlist" : "/instruments/screener"}${s ? `?${s}` : ""}`;
}

export function toggleCompare(current: string[], id: string): string[] {
  if (current.includes(id)) return current.filter((x) => x !== id);
  return current.length >= MAX_COMPARE ? current : [...current, id];
}

/** The saved watch list of the platform, or null when the answer is not one. Personal bookmarks; no authority. */
export function savedWatchlist(value: unknown): string[] | null {
  const ids = rec(value) ? value.instrument_ids : undefined;
  return Array.isArray(ids) && ids.length <= MAX_WATCHLIST && ids.every((id) => typeof id === "string" && id !== "") ? (ids as string[]) : null;
}

/** Fallback while the saved list cannot be read: ids in a plain, non-sensitive cookie of this browser. */
export function parseWatchlist(value: string | undefined | null): string[] {
  if (!value) return [];
  let decoded = value;
  try { decoded = decodeURIComponent(value); } catch { return []; }
  return [...new Set(decoded.split("|").filter((id) => ID.test(id)))].slice(0, MAX_WATCHLIST);
}
export function serializeWatchlist(ids: string[]): string {
  return encodeURIComponent([...new Set(ids.filter((id) => ID.test(id)))].slice(0, MAX_WATCHLIST).join("|"));
}
export function toggleWatch(ids: string[], id: string): string[] {
  if (ids.includes(id)) return ids.filter((x) => x !== id);
  return ids.length >= MAX_WATCHLIST || !ID.test(id) ? ids : [...ids, id];
}

const rec = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const STATES = new Set(["AVAILABLE", "NOT_APPLICABLE", "NO_ADMITTED_FILINGS", "NO_ANNUAL_PERIOD", "FUNDAMENTALS_UNAVAILABLE"]);
const DECIMAL_TEXT = /^-?\d+(\.\d+)?$/;

export function validateScreenerView(raw: unknown): { ok: true; view: ScreenerView } | { ok: false; reason: string } {
  if (!rec(raw) || raw.schema_version !== "research-screener-v1") return { ok: false, reason: "unexpected schema version" };
  if (raw.state !== "AVAILABLE" && raw.state !== "UNAVAILABLE") return { ok: false, reason: "invalid state" };
  if (!Array.isArray(raw.rows) || !Array.isArray(raw.metrics) || !Array.isArray(raw.not_comparable) || !rec(raw.page)) return { ok: false, reason: "missing rows, metrics or page" };
  if (typeof raw.content_hash !== "string" || raw.content_hash.length !== 64) return { ok: false, reason: "missing content hash" };
  for (const m of raw.metrics) if (!rec(m) || typeof m.metric_id !== "string" || typeof m.label !== "string") return { ok: false, reason: "invalid metric definition" };
  for (const row of raw.rows) {
    if (!rec(row) || typeof row.instrument_id !== "string" || !STATES.has(String(row.state)) || !rec(row.metrics)) return { ok: false, reason: "invalid row" };
    for (const cell of Object.values(row.metrics)) {
      if (!rec(cell)) return { ok: false, reason: "invalid metric cell" };
      if (cell.state === "AVAILABLE") {
        if (typeof cell.value !== "string" || !DECIMAL_TEXT.test(cell.value)) return { ok: false, reason: "available metric without exact decimal text" };
      } else if (cell.state !== "UNAVAILABLE" || cell.value !== null) return { ok: false, reason: "unavailable metric must carry no value" };
    }
  }
  return { ok: true, view: raw as unknown as ScreenerView };
}

export function rowReasonText(row: ScreenerRow): string {
  switch (row.state) {
    case "NOT_APPLICABLE": return "Company fundamentals apply to equities only.";
    case "NO_ADMITTED_FILINGS": return "No company filings are on record for this date.";
    case "NO_ANNUAL_PERIOD": return "No annual report (10-K) is on record for this date.";
    case "FUNDAMENTALS_UNAVAILABLE": return "Fundamentals could not be shown in full (read bound exceeded); nothing partial is used.";
    default: return "";
  }
}

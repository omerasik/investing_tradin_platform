/**
 * TRADE-EXPLORER-UX-1: pure contract helpers for the read-only Trade Explorer.
 *
 * Nothing here computes a financial value. Every figure a reader sees is the backend's exact decimal
 * text; the only numeric conversion is ``plotNumber`` for a chart library's pixel placement, and a value
 * that cannot be converted is left out of the drawing and counted -- it is never drawn as zero.
 */

export type TradeDirection = "LONG" | "SHORT";
export type TradeStatus = "CLOSED" | "OPEN_AT_END_OF_DATA";

export type TradeRow = {
  trade_index: number;
  direction: TradeDirection;
  status: TradeStatus;
  exposure: string;
  entry_bar_index: number;
  entry_at: string;
  entry_price: string;
  last_held_bar_index: number;
  last_held_bar_at: string;
  last_held_bar_price: string;
  exit_at: string | null;
  exit_price: string | null;
  holding_periods: number;
  holding_seconds: number;
  entry_turnover: string;
  entry_cost: string;
  exit_turnover: string | null;
  exit_cost: string | null;
  exit_cost_attribution: string;
  gross_return: string;
  net_return: string;
};

export type PageInfo = { limit: number; offset: number; returned: number; has_more: boolean };

export type TradeLedgerPage = {
  state: "AVAILABLE" | "NOT_RECORDED";
  experiment_id: string;
  evidence_classification: string;
  reason: string | null;
  ledger_id: string | null;
  content_hash: string | null;
  evidence_tier: string | null;
  claim_ceiling: string | null;
  claim: string | null;
  not_recorded: Record<string, string>;
  dataset_version_id: string | null;
  dataset_version: string | null;
  strategy_version: string | null;
  instrument_id: string | null;
  cost_model_version: string | null;
  first_bar_at: string | null;
  last_bar_at: string | null;
  bar_count: number | null;
  trade_count: number;
  filtered_count: number;
  applied_filters: Record<string, string>;
  reconciliation: Record<string, unknown>;
  trades: TradeRow[];
  page: PageInfo;
};

export type EquityPoint = {
  bar_index: number;
  exposure: string;
  strategy_equity: string;
  drawdown: string;
  realized_balance: string;
};

export type EquityDrawdownPage = {
  state: "AVAILABLE" | "UNAVAILABLE";
  experiment_id: string;
  evidence_classification: string;
  reason: string | null;
  content_hash: string | null;
  evidence_tier: string | null;
  claim_ceiling: string | null;
  valuation_frequency: string | null;
  strategy_equity_basis: string | null;
  realized_balance_basis: string | null;
  drawdown_basis: string | null;
  intraperiod_risk: Record<string, string>;
  bar_timestamps: Record<string, string>;
  limitations: string[];
  dataset_version_id: string | null;
  instrument_id: string | null;
  first_bar_at: string | null;
  last_bar_at: string | null;
  bar_count: number | null;
  summary: Record<string, string | number | boolean | null>;
  reconciliation: Record<string, unknown>;
  series: EquityPoint[];
  page: PageInfo;
};

export type ExperimentDetail = {
  experiment_id: string;
  strategy_id: string;
  strategy_version_id: string;
  strategy_version: string;
  dataset_version_id: string;
  dataset_version: string;
  feature_versions: string[];
  cost_model_version: string;
  parameters: Record<string, unknown>;
  created_at: string;
  evidence_classification: string;
  report: Record<string, string>;
  trade_ledger_materialized: boolean;
};

// ---------------------------------------------------------------------------------------------
// Query parameters (server-side filtering: the page never filters rows itself)
// ---------------------------------------------------------------------------------------------

export const PAGE_SIZES = [10, 25, 50, 100] as const;
export const DEFAULT_PAGE_SIZE = 25;
const MAX_OFFSET = 100_000;

export type ExplorerQuery = {
  direction?: TradeDirection;
  status?: TradeStatus;
  q?: string;
  order: "asc" | "desc";
  limit: number;
  offset: number;
};

export type ExplorerQueryResult = { query: ExplorerQuery; notices: string[] };

type Raw = Record<string, string | string[] | undefined>;

function single(raw: Raw, name: string): string | undefined {
  const value = raw[name];
  return Array.isArray(value) ? value[0] : value;
}

/** The three parts of the page. Only the open one is read from the server. */
export type ExplorerView = "result" | "time" | "trades";

/**
 * The part an address opens. Addresses written before the page had parts carry no ``view``: their own
 * filters say what they were for, so an old link still opens what it showed.
 */
export function explorerView(raw: Raw): ExplorerView {
  const view = single(raw, "view");
  if (view === "result" || view === "time" || view === "trades") return view;
  const has = (names: readonly string[]) => names.some((name) => (single(raw, name) ?? "") !== "");
  if (has(["pa_window", "pa_ppy", "pa_rf"])) return "time";
  return has(["direction", "status", "q", "order", "limit", "offset"]) ? "trades" : "result";
}

export function explorerHref(experimentId: string, view: ExplorerView = "result"): string {
  return `/backtests/${experimentId}/trades${view === "result" ? "" : `?view=${view}`}`;
}

/** Validate every parameter; an invalid one is dropped and reported, never guessed or coerced. */
export function parseExplorerQuery(raw: Raw): ExplorerQueryResult {
  const notices: string[] = [];
  const query: ExplorerQuery = { order: "asc", limit: DEFAULT_PAGE_SIZE, offset: 0 };
  const direction = single(raw, "direction");
  if (direction !== undefined && direction !== "") {
    if (direction === "LONG" || direction === "SHORT") query.direction = direction;
    else notices.push(`Ignored invalid direction filter "${direction.slice(0, 24)}".`);
  }
  const status = single(raw, "status");
  if (status !== undefined && status !== "") {
    if (status === "CLOSED" || status === "OPEN_AT_END_OF_DATA") query.status = status;
    else notices.push(`Ignored invalid status filter "${status.slice(0, 24)}".`);
  }
  const q = single(raw, "q")?.trim();
  if (q) {
    if (/^[0-9]{1,9}$/.test(q)) query.q = q;
    else notices.push("Ignored invalid search: enter a trade number or bar index (digits only).");
  }
  const order = single(raw, "order");
  if (order !== undefined && order !== "") {
    if (order === "asc" || order === "desc") query.order = order;
    else notices.push(`Ignored invalid sort order "${order.slice(0, 12)}".`);
  }
  const limit = single(raw, "limit");
  if (limit !== undefined && limit !== "") {
    const parsed = Number(limit);
    if (/^[0-9]{1,3}$/.test(limit) && (PAGE_SIZES as readonly number[]).includes(parsed)) query.limit = parsed;
    else notices.push(`Ignored invalid page size "${limit.slice(0, 8)}".`);
  }
  const offset = single(raw, "offset");
  if (offset !== undefined && offset !== "") {
    const parsed = Number(offset);
    if (/^[0-9]{1,6}$/.test(offset) && parsed <= MAX_OFFSET) query.offset = parsed;
    else notices.push(`Ignored invalid offset "${offset.slice(0, 8)}".`);
  }
  return { query, notices };
}

/** Canonical query string: only non-default values, fixed key order, so equal views have equal URLs. */
export function explorerSearch(query: ExplorerQuery, overrides: Partial<ExplorerQuery> = {}): string {
  const merged = { ...query, ...overrides };
  const params = new URLSearchParams();
  if (merged.direction) params.set("direction", merged.direction);
  if (merged.status) params.set("status", merged.status);
  if (merged.q) params.set("q", merged.q);
  if (merged.order !== "asc") params.set("order", merged.order);
  if (merged.limit !== DEFAULT_PAGE_SIZE) params.set("limit", String(merged.limit));
  if (merged.offset > 0) params.set("offset", String(merged.offset));
  return params.toString();
}

export function ledgerHref(experimentId: string, query: ExplorerQuery, overrides: Partial<ExplorerQuery> = {}): string {
  const search = explorerSearch(query, overrides);
  return `${explorerHref(experimentId, "trades")}${search ? `&${search}` : ""}`;
}

/** A trade-detail link carries the ledger's own filters and page so "back" returns to the same view. */
export function tradeHref(experimentId: string, tradeIndex: number, query: ExplorerQuery): string {
  const search = explorerSearch(query);
  return `/backtests/${experimentId}/trades/${tradeIndex}${search ? `?${search}` : ""}`;
}

/** The backend ledger query for a view (filters, order and page are all applied by the server). */
export function ledgerBackendQuery(query: ExplorerQuery): string {
  const params = new URLSearchParams({ limit: String(query.limit), offset: String(query.offset), order: query.order });
  if (query.direction) params.set("direction", query.direction);
  if (query.status) params.set("status", query.status);
  if (query.q) params.set("q", query.q);
  return params.toString();
}

// ---------------------------------------------------------------------------------------------
// Equity series assembled from pages: complete, contiguous, ordered, from one evidence version
// ---------------------------------------------------------------------------------------------

export const MAX_EQUITY_PAGES = 120;

export type AssembledEquity =
  | { ok: true; points: EquityPoint[]; first: EquityDrawdownPage }
  | { ok: false; reason: string };

/** Fail closed on a missing, duplicated, reordered or mixed-version point. */
export function assembleEquitySeries(pages: readonly EquityDrawdownPage[]): AssembledEquity {
  if (pages.length === 0) return { ok: false, reason: "NO_EQUITY_PAGE_RETURNED" };
  const first = pages[0];
  if (first.state !== "AVAILABLE") return { ok: false, reason: first.reason ?? "EQUITY_EVIDENCE_UNAVAILABLE" };
  const points: EquityPoint[] = [];
  let offset = 0;
  for (const page of pages) {
    if (page.state !== "AVAILABLE") return { ok: false, reason: page.reason ?? "EQUITY_EVIDENCE_UNAVAILABLE" };
    if (page.content_hash !== first.content_hash) return { ok: false, reason: "EQUITY_PAGES_FROM_DIFFERENT_EVIDENCE_VERSIONS" };
    if (page.page.offset !== offset) return { ok: false, reason: "EQUITY_PAGE_OFFSET_DISCONTINUITY" };
    if (page.series.length !== page.page.returned) return { ok: false, reason: "EQUITY_PAGE_RETURNED_COUNT_MISMATCH" };
    for (const point of page.series) {
      if (point.bar_index !== points.length) return { ok: false, reason: "EQUITY_POINT_MISSING_DUPLICATED_OR_OUT_OF_ORDER" };
      points.push(point);
    }
    offset += page.series.length;
  }
  const last = pages[pages.length - 1];
  if (last.page.has_more) return { ok: false, reason: "EQUITY_SERIES_INCOMPLETE" };
  if (first.bar_count === null || points.length !== first.bar_count) return { ok: false, reason: "EQUITY_POINT_COUNT_DIFFERS_FROM_BAR_COUNT" };
  return { ok: true, points, first };
}

// ---------------------------------------------------------------------------------------------
// Chart identity and recorded markers
// ---------------------------------------------------------------------------------------------

export type ChartSeriesRef = {
  manifest_hash: string;
  dataset_version_id: string;
  instrument: string | null;
  timeframes: string[];
  label: string;
};

/** A catalogued series may annotate a ledger only when it is the very same dataset (and instrument). */
export function chartIdentity(
  series: Pick<ChartSeriesRef, "dataset_version_id" | "instrument">,
  ledger: Pick<TradeLedgerPage, "dataset_version_id" | "instrument_id">,
): { ok: true } | { ok: false; reason: string } {
  if (!ledger.dataset_version_id) return { ok: false, reason: "LEDGER_DATASET_IDENTITY_MISSING" };
  if (series.dataset_version_id !== ledger.dataset_version_id) return { ok: false, reason: "CHART_DATASET_DIFFERS_FROM_LEDGER" };
  if (series.instrument !== null && ledger.instrument_id && series.instrument !== ledger.instrument_id) {
    return { ok: false, reason: "CHART_INSTRUMENT_DIFFERS_FROM_LEDGER" };
  }
  return { ok: true };
}

/** Catalogue series whose dataset identity (and instrument, when named) is the ledger's own. */
export function matchingChartSeries<T extends Pick<ChartSeriesRef, "dataset_version_id" | "instrument">>(
  catalog: readonly T[],
  ledger: Pick<TradeLedgerPage, "dataset_version_id" | "instrument_id">,
): T[] {
  return catalog.filter((item) => chartIdentity(item, ledger).ok);
}

export type CandleSpan = { open_at: string; close_at: string };

export type TradeMarker = {
  kind: "ENTRY" | "EXIT";
  /** The ledger's recorded instant and price text; the marker is placed, never recomputed. */
  at: string;
  price: string;
  /** Index of the served candle containing ``at``, or ``null`` when it lies outside the loaded range. */
  candle: number | null;
};

function locate(at: string, candles: readonly CandleSpan[]): number | null {
  const instant = Date.parse(at);
  if (Number.isNaN(instant)) return null;
  const index = candles.findIndex((c) => Date.parse(c.open_at) <= instant && instant < Date.parse(c.close_at));
  return index >= 0 ? index : null;
}

/** Entry and (when recorded) exit markers from the ledger row only; an open trade has no exit marker. */
export function tradeMarkers(trade: TradeRow, candles: readonly CandleSpan[]): TradeMarker[] {
  const markers: TradeMarker[] = [{ kind: "ENTRY", at: trade.entry_at, price: trade.entry_price, candle: locate(trade.entry_at, candles) }];
  if (trade.exit_at !== null && trade.exit_price !== null) {
    markers.push({ kind: "EXIT", at: trade.exit_at, price: trade.exit_price, candle: locate(trade.exit_at, candles) });
  }
  return markers;
}

/** A length of time in the largest unit that divides it exactly: 172800 is "2 days", never a rounded figure. */
export function durationText(seconds: number): string | null {
  if (!Number.isInteger(seconds) || seconds < 0) return null;
  for (const [size, name] of [[86_400, "day"], [3_600, "hour"], [60, "minute"]] as const) {
    if (seconds > 0 && seconds % size === 0) return `${seconds / size} ${name}${seconds === size ? "" : "s"}`;
  }
  return `${seconds} second${seconds === 1 ? "" : "s"}`;
}

/** Presentation-only conversion for a chart library; ``null`` (never ``0``) when it is not a finite number. */
export function plotNumber(text: string): number | null {
  if (!/^-?\d+(\.\d+)?$/.test(text)) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

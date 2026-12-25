import { readFileSync } from "node:fs";
import { createServer, type Server } from "node:http";
import { join } from "node:path";

import { chartIndicatorsResponse, indicatorChartSeries } from "./chart-indicators-stub";

/**
 * A deterministic stand-in for the protected operator API, used only by the evidence-review browser
 * spec. The dashboard's Next.js server reads the backend server-side, so a browser-level request
 * mock cannot reach it; this stub is what that server is configured (via
 * ``review-stub.dashboard.config.json``) to call. Fixtures are real server output (generated from
 * the Python builders), so the browser exercises the same contract the parsers enforce.
 *
 * ``mode`` selects what every evidence endpoint answers:
 *   populated   -> a populated page (or an OPEN OR-9 gate)
 *   empty       -> the server's own UNAVAILABLE page with a stable reason code
 *   unavailable -> HTTP 503 (backend down)
 *   invalid     -> HTTP 200 whose body breaks the contract (adds a forbidden ``score`` key)
 */
export type StubMode = "populated" | "empty" | "unavailable" | "invalid";

export const STUB_API_PORT = 8791;
export const STUB_OPERATOR_TOKEN = "review-stub-operator-token"; // pragma: allowlist secret

const FIXTURES = join(__dirname, "fixtures");
const PAGES: Record<string, string> = {
  "/operator-dashboard/opportunity-review": "opportunity-review",
  "/operator-dashboard/pit-evidence-coverage": "pit-coverage",
  "/operator-dashboard/research-campaign-summary": "campaign-summary",
};

function fixture(name: string, mode: "populated" | "empty"): Record<string, unknown> {
  return JSON.parse(readFileSync(join(FIXTURES, `${name}.${mode}.json`), "utf8"));
}

function overview(mode: StubMode): Record<string, unknown> {
  const gate = { gate: "OR-9", topic: "which candidates to watch, alerts", evidence: "no ACTIVE watch list recorded" };
  const gates = mode === "empty"
    ? [{ gate: "OR-7", topic: "holdout", status: "OPEN", evidence: "holdout unopened" }]
    : [{ ...gate, status: "OPEN" }];
  return mode === "invalid" ? { owner_gates: [{ ...gate, status: "READY" }] } : { owner_gates: gates };
}

// ---- Trade Explorer routes: fixtures are real Python builder output (see generate_trade_explorer_fixtures.py) ----
export const EXPLORER_EXPERIMENT = "11111111-1111-4111-8111-111111111111";
/** An experiment with no materialized ledger and no matching chart dataset. */
export const EXPLORER_EXPERIMENT_NO_LEDGER = "55555555-5555-4555-8555-555555555555";
/** A ledger exists but the sealed dataset's bar times cannot be recovered: calendar and rolling are UNAVAILABLE. */
export const EXPLORER_EXPERIMENT_NO_TIMES = "88888888-8888-4888-8888-888888888888";
/** A ledger, verified times and an explicit synthetic benchmark association whose bars align exactly. */
export const EXPLORER_EXPERIMENT_BENCHMARK = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
/** The same, but the declared benchmark's bars are one day late: the benchmark section is UNAVAILABLE. */
export const EXPLORER_EXPERIMENT_BENCHMARK_MISALIGNED = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";
export const EXPLORER_CHART_HASH = "c".repeat(64);
export const EXPLORER_OTHER_CHART_HASH = "d".repeat(64);
/** The stub serves at most this many equity points per page whatever limit is asked, exercising paging. */
const EQUITY_PAGE_CAP = 25;

type Json = Record<string, unknown>;
/** When false the catalogue holds no series carrying the experiment's dataset identity. */
let chartMatches = true;
const explorer = (name: string) => JSON.parse(readFileSync(join(FIXTURES, `trade-explorer.${name}.json`), "utf8"));

function explorerResponse(url: URL, mode: StubMode): { status: number; body: unknown } | undefined {
  const match = /^\/operator-dashboard\/experiments\/([0-9a-f-]{36})(\/trade-ledger|\/equity-drawdown|\/performance)?$/.exec(url.pathname);
  const params = url.searchParams;
  const integer = (name: string, fallback: number, min: number, max: number): number | undefined => {
    const raw = params.get(name);
    if (raw === null) return fallback;
    const value = Number(raw);
    return /^-?\d+$/.test(raw) && value >= min && value <= max ? value : undefined;
  };
  if (!match && !url.pathname.startsWith("/operator-dashboard/chart-series") && url.pathname !== "/operator-dashboard/experiments") return undefined;
  if (url.pathname === "/operator-dashboard/experiments") {
    if (mode === "unavailable") return { status: 503, body: { detail: "Dashboard evidence unavailable." } };
    const experiment = explorer("experiment") as Json;
    const item = (id: string) => ({
      experiment_id: id, strategy_id: experiment.strategy_id, strategy_version_id: experiment.strategy_version_id,
      strategy_version: experiment.strategy_version, dataset_version: experiment.dataset_version, feature_versions: [],
      cost_model_version: experiment.cost_model_version, created_at: experiment.created_at, evaluated_at: null,
      status: "RESEARCH_ONLY", evidence_classification: "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY",
    });
    return { status: 200, body: { state: "AVAILABLE", items: [item(EXPLORER_EXPERIMENT), item(EXPLORER_EXPERIMENT_NO_LEDGER)],
      page: { limit: 20, offset: 0, returned: 2, has_more: false } } };
  }
  if (mode === "unavailable") return { status: 503, body: { detail: "Dashboard evidence unavailable." } };
  if (match) {
    const [, id, kind] = match;
    const known = id === EXPLORER_EXPERIMENT || id === EXPLORER_EXPERIMENT_NO_LEDGER || id === EXPLORER_EXPERIMENT_NO_TIMES
      || id === EXPLORER_EXPERIMENT_BENCHMARK || id === EXPLORER_EXPERIMENT_BENCHMARK_MISALIGNED;
    if (!known) return { status: 404, body: { detail: "Dashboard evidence not found." } };
    const withLedger = id !== EXPLORER_EXPERIMENT_NO_LEDGER;
    const experiment = explorer("experiment") as Json;
    if (!kind) {
      return { status: 200, body: withLedger ? experiment : {
        ...experiment, experiment_id: id, dataset_version_id: "66666666-6666-4666-8666-666666666666",
        dataset_version: "synthetic-fixture-bars-2", trade_ledger_materialized: false, report: { total_return: "0.01" },
      } };
    }
    const classification = "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY";
    if (kind === "/performance") {
      // Fixtures are real build_performance_view_v1 output for the assumption sets below; the stub never computes.
      const performance = explorer("performance") as Record<string, Json>;
      const keys = ["window_length", "periods_per_year", "risk_free_per_period"];
      const supplied = keys.filter((key) => params.has(key));
      if ([...params.keys()].some((key) => !keys.includes(key))) return { status: 422, body: { detail: "Invalid query." } };
      if (!withLedger) return { status: 200, body: { ...performance.unavailable, experiment_id: id } };
      const benchmarkPrefix = id === EXPLORER_EXPERIMENT_BENCHMARK ? "bench-" : null;
      if (id === EXPLORER_EXPERIMENT_BENCHMARK_MISALIGNED) return { status: 200, body: { ...performance["bench-misaligned"], experiment_id: id } };
      if (benchmarkPrefix) {
        const benchKey = supplied.length === 0 ? "bench-bare"
          : `${benchmarkPrefix}${params.get("window_length")}-${params.get("periods_per_year")}-${params.get("risk_free_per_period")}`;
        if (supplied.length !== 0 && (supplied.length !== 3 || !performance[benchKey])) return { status: 422, body: { detail: "Unsupported assumptions in the stub." } };
        return { status: 200, body: { ...performance[benchKey], experiment_id: id } };
      }
      if (supplied.length === 0) {
        return { status: 200, body: { ...(id === EXPLORER_EXPERIMENT_NO_TIMES ? performance["no-times"] : performance.bare), experiment_id: id } };
      }
      const key = `${params.get("window_length")}-${params.get("periods_per_year")}-${params.get("risk_free_per_period")}`;
      if (supplied.length !== 3 || !performance[key]) return { status: 422, body: { detail: "Unsupported assumptions in the stub." } };
      return { status: 200, body: { ...(id === EXPLORER_EXPERIMENT_NO_TIMES ? performance["no-times"] : performance[key]), experiment_id: id } };
    }
    if (kind === "/trade-ledger") {
      const limit = integer("limit", 200, 1, 500);
      const offset = integer("offset", 0, 0, 100_000);
      const tradeIndex = params.get("trade_index") === null ? null : integer("trade_index", 0, 0, 1_000_000);
      const q = params.get("q");
      const direction = params.get("direction");
      const status = params.get("status");
      const order = params.get("order") ?? "asc";
      if (limit === undefined || offset === undefined || tradeIndex === undefined || (q !== null && !/^\d{1,9}$/.test(q))
        || (direction !== null && !["LONG", "SHORT"].includes(direction)) || (status !== null && !["CLOSED", "OPEN_AT_END_OF_DATA"].includes(status))
        || !["asc", "desc"].includes(order)) return { status: 422, body: { detail: "Invalid query." } };
      const page = (matches: Json[], view: Json, total: number) => {
        const rows = matches.slice(offset, offset + limit);
        return { ...view, evidence_classification: classification, trade_count: total, filtered_count: matches.length,
          applied_filters: {}, trades: rows, page: { limit, offset, returned: rows.length, has_more: offset + limit < matches.length } };
      };
      if (!withLedger) {
        return { status: 200, body: page([], { state: "NOT_RECORDED", experiment_id: id, reason: "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT", not_recorded: {} }, 0) };
      }
      const { trades, ...view } = explorer("ledger") as Json & { trades: Json[] };
      const matches = trades
        .filter((t) => (direction === null || t.direction === direction) && (status === null || t.status === status)
          && (tradeIndex === null || t.trade_index === tradeIndex)
          && (q === null || [t.trade_index, t.entry_bar_index, t.last_held_bar_index].includes(Number(q))))
        .sort((a, b) => (order === "desc" ? -1 : 1) * ((a.trade_index as number) - (b.trade_index as number)));
      return { status: 200, body: page(matches, view, trades.length) };
    }
    const limit = integer("limit", 500, 1, 1000);
    const offset = integer("offset", 0, 0, 100_000);
    if (limit === undefined || offset === undefined) return { status: 422, body: { detail: "Invalid query." } };
    if (!withLedger) {
      return { status: 200, body: { state: "UNAVAILABLE", experiment_id: id, evidence_classification: classification,
        reason: "NO_TRADE_LEDGER_MATERIALIZED_FOR_THIS_EXPERIMENT", series: [], page: { limit, offset, returned: 0, has_more: false } } };
    }
    const { series, ...view } = explorer("equity") as Json & { series: Json[] };
    const size = Math.min(limit, EQUITY_PAGE_CAP);
    const rows = series.slice(offset, offset + size);
    return { status: 200, body: { ...view, experiment_id: id, evidence_classification: classification, series: rows,
      page: { limit: size, offset, returned: rows.length, has_more: offset + size < series.length } } };
  }
  const series = (hash: string, dataset: string, label: string) => ({
    manifest_hash: hash, frame_kind: "BARS", label, dataset_version_id: dataset, instrument: null, row_count: 64,
    tier_ceiling: "T1_RETROSPECTIVE", timeframes: ["1d"], window: null,
  });
  const equityView = explorer("experiment") as Json;
  if (url.pathname === "/operator-dashboard/chart-series") {
    return { status: 200, body: { state: "AVAILABLE", version: "instrument-chart-v1", items: [
      series(EXPLORER_OTHER_CHART_HASH, "77777777-7777-4777-8777-777777777777", "Another dataset"),
      ...(chartMatches ? [series(EXPLORER_CHART_HASH, String(equityView.dataset_version_id), "Fictional bars")] : []),
      indicatorChartSeries(),
    ] } };
  }
  if (url.pathname === `/operator-dashboard/chart-series/${EXPLORER_CHART_HASH}/candles`) {
    const end = Date.parse(params.get("end") ?? "9999-01-01T00:00:00Z");
    const limit = Number(params.get("limit") ?? 2000);
    const all = (explorer("candles") as Json[]).filter((c) => Date.parse(c.open_at as string) < end);
    const candles = all.slice(Math.max(0, all.length - limit));
    return { status: 200, body: { state: "AVAILABLE", version: "instrument-chart-v1", series: series(EXPLORER_CHART_HASH, String(equityView.dataset_version_id), "Fictional bars"),
      timeframe: params.get("timeframe") ?? "1d", coverage: { first_bar_at: "2026-01-01T00:00:00Z", last_bar_close_at: "2026-03-06T00:00:00Z", source_bars: 64,
        source_bar_seconds: 86400, expected_source_bars: 64, missing_source_bars: 0, holdout_boundary: null },
      candles, partial_candles: 0, gaps: [], end: params.get("end"), earlier_end: null, limitations: [] } };
  }
  return { status: 404, body: { detail: "Dashboard evidence not found." } };
}

// ---- Instruments and company fundamentals: fundamentals fixtures are real build_fundamentals_workspace_v1 output ----
export const FUNDAMENTALS_EQUITY = "US:XNAS:FICT";
export const FUNDAMENTALS_EQUITY_NO_FILINGS = "US:XNAS:NOFIL";
export const FUNDAMENTALS_EQUITY_PRICED = "US:XNAS:FICTPX";
export const FUNDAMENTALS_CRYPTO = "CRYPTO:SPOT:FIXBTC";
/** The first revision of the fixture company's 2024 annual report is restated at this instant. */
const FUNDAMENTALS_RESTATEMENT_AT = Date.parse("2025-09-01T14:00:00Z");
const fundamentalsFixtures = () => JSON.parse(readFileSync(join(FIXTURES, "fundamentals.workspace.json"), "utf8")) as Record<string, Json>;

function instrumentRow(id: string, symbol: string, assetClass: string): Json {
  return { instrument_id: id, canonical_symbol: symbol, asset_class: assetClass, venue: assetClass === "CRYPTO" ? "BYBIT" : "XNAS",
    lifecycle_status: "ACTIVE", valid_from: "2020-01-01T00:00:00Z", valid_until: null, synthetic_demo: false,
    latest_dataset_version: null, identifier_mapping_count: 0, ambiguous_mapping: false };
}
const INSTRUMENT_ROWS = [
  instrumentRow(FUNDAMENTALS_EQUITY, "FICT", "EQUITY"), instrumentRow(FUNDAMENTALS_EQUITY_NO_FILINGS, "NOFIL", "EQUITY"),
  instrumentRow(FUNDAMENTALS_CRYPTO, "FIXBTC", "CRYPTO"),
];

// The price fixtures are real share_price_chart_v1 and share_price_board_v1 output over invented prices (generate_share_price_fixture.py).
function sharePriceResponse(url: URL, mode: StubMode): { status: number; body: unknown } | undefined {
  if (url.pathname === "/personal-price-alerts" && mode !== "unavailable") return { status: 200, body: { version: "personal-price-alerts-v1", maximum: 50, alerts: [] } };
  if (url.pathname === "/operator-dashboard/investment-opportunities" && mode !== "unavailable") return { status: 200, body: JSON.parse(readFileSync(join(FIXTURES, "investment-opportunities.json"), "utf8")) };
  if (!url.pathname.startsWith("/operator-dashboard/share-price-")) return undefined;
  if (mode === "unavailable") return { status: 503, body: { detail: "Dashboard evidence unavailable." } };
  if (url.pathname.endsWith("-board")) return { status: 200, body: JSON.parse(readFileSync(join(FIXTURES, "share-price-board.json"), "utf8")) };
  const chart = JSON.parse(readFileSync(join(FIXTURES, "share-price-chart.json"), "utf8")) as Json;
  const id = url.searchParams.get("instrument_id");
  if (id === FUNDAMENTALS_EQUITY_PRICED && url.searchParams.get("as_of") === null) return { status: 200, body: chart };
  const reason = id === FUNDAMENTALS_EQUITY_PRICED ? "NO_PRICE_KNOWN_AT_THIS_DATE" : "NO_RECORDED_PRICE_OF_THIS_SHARE";
  return { status: 200, body: { ...chart, instrument_id: id, state: "UNAVAILABLE", reason, currency: null, provider: null, invented: null, bars: [], ranges: [], splits: [], missing: [] } };
}

function instrumentsResponse(url: URL, mode: StubMode): { status: number; body: unknown } | undefined {
  const fundamentals = /^\/operator-dashboard\/fundamentals\/(.+)$/.exec(url.pathname);
  const detail = /^\/operator-dashboard\/instruments\/(.+)$/.exec(url.pathname);
  if (url.pathname !== "/operator-dashboard/instruments" && !fundamentals && !detail) return undefined;
  if (mode === "unavailable") return { status: 503, body: { detail: "Dashboard evidence unavailable." } };
  if (url.pathname === "/operator-dashboard/instruments") {
    return { status: 200, body: { state: "AVAILABLE", items: INSTRUMENT_ROWS, page: { limit: 20, offset: 0, returned: INSTRUMENT_ROWS.length, has_more: false } } };
  }
  if (fundamentals) {
    const id = decodeURIComponent(fundamentals[1]);
    const fixtures = fundamentalsFixtures();
    if (id === FUNDAMENTALS_EQUITY_PRICED) return { status: 200, body: fixtures.priced };
    if (id === FUNDAMENTALS_EQUITY_NO_FILINGS) return { status: 200, body: fixtures["no-filings"] };
    if (id === FUNDAMENTALS_CRYPTO) return { status: 200, body: fixtures["not-applicable"] };
    if (id !== FUNDAMENTALS_EQUITY) return { status: 404, body: { detail: "Dashboard evidence not found." } };
    const asOf = url.searchParams.get("as_of");
    if (mode === "invalid") return { status: 200, body: { ...fixtures.current, periods: { annual: [], quarterly: "x" } } };
    if (asOf !== null && Number.isNaN(Date.parse(asOf))) return { status: 422, body: { detail: "Invalid query." } };
    const early = asOf !== null && Date.parse(asOf) < FUNDAMENTALS_RESTATEMENT_AT;
    return { status: 200, body: early ? fixtures["before-restatement"] : fixtures.current };
  }
  const id = decodeURIComponent((detail as RegExpExecArray)[1]);
  const row = INSTRUMENT_ROWS.find((r) => r.instrument_id === id);
  if (!row) return { status: 404, body: { detail: "Dashboard evidence not found." } };
  return { status: 200, body: { ...row, instrument_type: row.asset_class === "EQUITY" ? "COMMON_STOCK" : "SPOT", exchange_name: "Fictional Exchange",
    mic: null, base_currency: "USD", quote_currency: "USD", settlement_currency: "USD", contract_multiplier: "1", contract_size: "1",
    tick_size: "0.01", lot_size: "1", price_precision: 2, quantity_precision: 0, trading_timezone: "UTC", market_session_type: "REGULAR",
    representation_kind: "SPOT", isin: null, cusip: null, registered_at: "2020-01-01T00:00:00Z", identifier_mappings: [],
    symbol_mappings: [], lifecycle_events: [], dataset_versions: [] } };
}

// ---- Stock screener: rows are real screener_row_v1 output (generate_screener_fixtures.py); the stub only filters, sorts and pages them ----
type ScreenerCellStub = { state: string; value: string | null };
type ScreenerRowStub = { instrument_id: string; symbol: string; state: string; metrics: Record<string, ScreenerCellStub> };
const screenerFixture = () => JSON.parse(readFileSync(join(FIXTURES, "screener.rows.json"), "utf8")) as { as_of: string; metrics: Json[]; rows: ScreenerRowStub[] };

function screenerResponse(url: URL, mode: StubMode): { status: number; body: unknown } | undefined {
  if (url.pathname !== "/operator-dashboard/screener") return undefined;
  if (mode === "unavailable") return { status: 503, body: { detail: "Dashboard evidence unavailable." } };
  const fx = screenerFixture();
  const query = (url.searchParams.get("query") ?? "").toLowerCase();
  const asset = url.searchParams.get("asset_class");
  const ids = url.searchParams.getAll("instrument_id");
  const filters = url.searchParams.getAll("filter").map((f) => f.split(":"));
  if (filters.some((f) => f.length !== 3 || Number.isNaN(Number(f[2])))) return { status: 422, body: { detail: "screener_filter_operand_not_a_decimal" } };
  let rows = fx.rows.filter((r) => (ids.length ? ids.includes(r.instrument_id) : true)
    && (!query || r.symbol.toLowerCase().includes(query) || r.instrument_id.toLowerCase().includes(query))
    && (!asset || (asset === "ETF" ? r.instrument_id.includes("ARCX") : !r.instrument_id.includes("ARCX"))));
  const universe = rows.length;
  const excluded: Record<string, number> = Object.fromEntries(filters.map((f) => [f.join(":"), 0]));
  const ops: Record<string, (a: number, b: number) => boolean> = { gte: (a, b) => a >= b, lte: (a, b) => a <= b, gt: (a, b) => a > b, lt: (a, b) => a < b, eq: (a, b) => a === b };
  rows = rows.filter((r) => filters.every(([metric, op, value]) => {
    const cell = r.metrics[metric];
    if (!cell || cell.state !== "AVAILABLE" || cell.value === null) { excluded[`${metric}:${op}:${value}`] += 1; return false; }
    return ops[op](Number(cell.value), Number(value));
  }));
  const [key, dir = key === "symbol" ? "asc" : "desc"] = (url.searchParams.get("sort") ?? "symbol:asc").split(":");
  const sign = dir === "desc" ? -1 : 1;
  rows = [...rows].sort((a, b) => {
    if (key === "symbol") return sign * a.symbol.localeCompare(b.symbol);
    const av = a.metrics[key]?.state === "AVAILABLE" ? Number(a.metrics[key].value) : null;
    const bv = b.metrics[key]?.state === "AVAILABLE" ? Number(b.metrics[key].value) : null;
    if (av === null || bv === null) return av === bv ? a.symbol.localeCompare(b.symbol) : av === null ? 1 : -1;
    return sign * (av - bv);
  });
  const limit = Number(url.searchParams.get("limit") ?? 25), offset = Number(url.searchParams.get("offset") ?? 0);
  const page = rows.slice(offset, offset + limit);
  const body = {
    schema_version: "research-screener-v1", state: page.length ? "AVAILABLE" : "UNAVAILABLE", reason: page.length ? null : "NO_INSTRUMENT_MATCHES",
    as_of: url.searchParams.get("as_of") ?? fx.as_of, query: url.searchParams.get("query"), asset_class: asset, filters: url.searchParams.getAll("filter"),
    sort: url.searchParams.get("sort") ?? "symbol:asc", universe_size: universe, with_fundamentals: fx.rows.filter((r) => r.state === "AVAILABLE").length,
    matched: rows.length, excluded_unavailable: excluded, not_comparable: [], page: { limit, offset, returned: page.length, has_more: offset + limit < rows.length },
    metrics: fx.metrics, rows: page, limitations: ["NO_SCORE_RANKING_OR_BUY_SELL_SIGNAL_IS_PRODUCED", "RESEARCH_EVIDENCE_ONLY_NOT_EXECUTABLE_AUTHORITY"],
    content_hash: "a".repeat(64),
  };
  return mode === "invalid" ? { status: 200, body: { ...body, rows: [{ ...page[0], metrics: { gross_margin: { state: "UNAVAILABLE", value: "0" } } }] } } : { status: 200, body };
}

export type StubApi = { setMode(mode: StubMode): void; setChartMatches(matches: boolean): void; requests: string[]; close(): Promise<void> };

export async function startStubApi(): Promise<StubApi> {
  let mode: StubMode = "populated";
  const requests: string[] = [];
  const server: Server = createServer((request, response) => {
    const url = new URL(request.url ?? "/", "http://stub.local");
    const send = (status: number, body: unknown) => {
      response.writeHead(status, { "Content-Type": "application/json" });
      response.end(JSON.stringify(body));
    };
    if (request.headers.authorization !== `Bearer ${STUB_OPERATOR_TOKEN}`) return send(401, { detail: "Unauthorized." });
    if (request.method !== "GET") return send(405, { detail: "Method not allowed." });
    requests.push(`${url.pathname}${url.search}`);
    const screenerReply = screenerResponse(url, mode);
    if (screenerReply) return send(screenerReply.status, screenerReply.body);
    const indicatorReply = chartIndicatorsResponse(url);
    if (indicatorReply) return send(indicatorReply.status, indicatorReply.body);
    const instrumentReply = sharePriceResponse(url, mode) ?? instrumentsResponse(url, mode);
    if (instrumentReply) return send(instrumentReply.status, instrumentReply.body);
    const explorerReply = explorerResponse(url, mode);
    if (explorerReply) return send(explorerReply.status, explorerReply.body);
    const name = PAGES[url.pathname];
    if (url.pathname === "/operator-dashboard/research-terminal/overview") {
      return mode === "unavailable" ? send(503, { detail: "Dashboard evidence unavailable." }) : send(200, overview(mode));
    }
    if (!name) return send(404, { detail: "Dashboard evidence not found." });
    if (mode === "unavailable") return send(503, { detail: "Dashboard evidence unavailable." });
    if (mode === "invalid") return send(200, { ...fixture(name, "populated"), score: 1 });
    return send(200, fixture(name, mode));
  });
  await new Promise<void>((resolve) => server.listen(STUB_API_PORT, "127.0.0.1", resolve));
  return {
    setMode(next) { mode = next; },
    setChartMatches(matches) { chartMatches = matches; },
    requests,
    close: () => new Promise<void>((resolve) => { server.close(() => resolve()); }),
  };
}

/**
 * Performance Analytics: pure contract helpers for the read-only workspace inside the Trade Explorer.
 *
 * Nothing here computes a financial value. Every figure is the backend's exact decimal text, produced by the
 * pinned analytics modules (drawdown, rolling, calendar); the frontend only validates the contract, selects
 * series for drawing and places pixels. ``plotNumber`` is the sole numeric conversion (chart placement and
 * colour bins) and a value it cannot convert is left out and counted, never drawn as zero.
 *
 * The viewer's assumptions (rolling window, periods per year, per-period risk-free rate) have NO default: they
 * are forwarded only when the reader chose them, and the server reports them as ASSUMPTIONS_NOT_SUPPLIED otherwise.
 */

export const PERFORMANCE_WINDOWS = [20, 30, 60, 90, 180, 252] as const;
export const PERFORMANCE_PERIODS_PER_YEAR = [252, 260, 365] as const;

export type SectionState = "AVAILABLE" | "UNAVAILABLE";

export type PerformanceAssumptions = { window: number; periodsPerYear: number; riskFree: string };

export type PerformanceQueryResult = { assumptions: PerformanceAssumptions | null; notices: string[] };

type Raw = Record<string, string | string[] | undefined>;

function single(raw: Raw, name: string): string | undefined {
  const value = raw[name];
  return Array.isArray(value) ? value[0] : value;
}

/** Valid only when all three were supplied and well formed; a partial or malformed set is dropped and reported. */
export function parsePerformanceQuery(raw: Raw): PerformanceQueryResult {
  const window = single(raw, "pa_window");
  const ppy = single(raw, "pa_ppy");
  const riskFree = single(raw, "pa_rf");
  const supplied = [window, ppy, riskFree].filter((value) => value !== undefined && value !== "");
  if (supplied.length === 0) return { assumptions: null, notices: [] };
  const notices: string[] = [];
  if (supplied.length !== 3) notices.push("Rolling analytics need the window, periods per year and risk-free rate together; none was applied.");
  else {
    const windowNumber = Number(window);
    if (!/^[0-9]{1,4}$/.test(window as string) || windowNumber < 2 || windowNumber > 1000) notices.push("Ignored invalid rolling window (2 to 1000 periods).");
    else if (!(PERFORMANCE_PERIODS_PER_YEAR as readonly number[]).includes(Number(ppy)) || !/^[0-9]{3}$/.test(ppy as string)) notices.push("Ignored unsupported periods per year (252, 260 or 365).");
    else if (!/^0(\.[0-9]{1,18})?$/.test(riskFree as string)) notices.push("Ignored invalid per-period risk-free rate (a decimal below 1 with at most 18 places).");
    else return { assumptions: { window: windowNumber, periodsPerYear: Number(ppy), riskFree: riskFree as string }, notices };
  }
  return { assumptions: null, notices };
}

/** The backend query for the reader's chosen assumptions (empty when none were chosen). */
export function performanceBackendQuery(assumptions: PerformanceAssumptions | null): string {
  if (!assumptions) return "";
  const params = new URLSearchParams({
    window_length: String(assumptions.window), periods_per_year: String(assumptions.periodsPerYear),
    risk_free_per_period: assumptions.riskFree,
  });
  return params.toString();
}

export type Bucket = {
  kind: string;
  label: string;
  start: string;
  end: string;
  observed_periods: number;
  missing_periods: number;
  expected_periods: number | null;
  status: "COMPLETE" | "PARTIAL" | "UNAVAILABLE";
  reasons: string[];
  value: string | null;
};

export type RollingWindow = {
  end_index: number;
  end_bar_index: number;
  start_date: string;
  end_date: string;
  complete: boolean;
  metrics: Record<string, string | null>;
  reasons: Record<string, string>;
};

export type Episode = {
  peak_index: number;
  trough_index: number;
  recovery_index: number | null;
  peak_date: string | null;
  trough_date: string | null;
  recovery_date: string | null;
  depth: string;
  periods_peak_to_trough: number;
  periods_trough_to_recovery: number | null;
  periods_underwater: number;
  recovered: boolean;
};

export type BenchmarkMetric = { value: string | null; unit: string; reason: string | null };
export type BenchmarkPoint = { bar_index: number; time: string; strategy: string; benchmark: string };
export type BenchmarkSection = {
  state: SectionState; reason?: string | null; exposed_metrics?: string[];
  association?: Record<string, string>;
  verification?: Record<string, string | number>;
  relative?: { state: SectionState; reason?: string; calculation_version?: string; result_hash?: string; input_hash?: string; periods_per_year?: number };
  metrics?: Record<string, BenchmarkMetric>;
  chart?: { basis: string; quantum: string; points: BenchmarkPoint[] };
};

export const BENCHMARK_TOTALS = [
  { name: "strategy_total_return", label: "Strategy total return", kind: "percent" },
  { name: "benchmark_total_return", label: "Benchmark total return", kind: "percent" },
  { name: "excess_total_return", label: "Excess total return", kind: "percent" },
] as const;
export const BENCHMARK_RELATIVE = [
  { name: "alpha_annualized", label: "Alpha (annualized)", kind: "percent" },
  { name: "beta", label: "Beta", kind: "ratio" },
  { name: "correlation", label: "Correlation", kind: "ratio" },
  { name: "tracking_error", label: "Tracking error", kind: "percent" },
  { name: "information_ratio", label: "Information ratio", kind: "ratio" },
  { name: "mean_active_return_annualized", label: "Active return (annualized)", kind: "percent" },
  { name: "up_capture", label: "Up capture", kind: "ratio" },
  { name: "down_capture", label: "Down capture", kind: "ratio" },
] as const;

export type PerformanceView = {
  schema_version: string;
  state: SectionState;
  experiment_id: string;
  evidence_classification: string;
  reason: string | null;
  content_hash: string | null;
  evidence: Record<string, string | number | null>;
  time_mapping: Record<string, string | number | null>;
  sections: Record<string, string>;
  drawdown: {
    state: SectionState; reason?: string; dates?: string; calculation_version?: string; result_hash?: string;
    summary?: Record<string, string | number>; reconciliation?: Record<string, string | boolean | null>; episodes?: Episode[];
  };
  rolling: {
    state: SectionState; reason?: string | null; calculation_version?: string; result_hash?: string; valuation_frequency?: string;
    assumptions?: Record<string, string | number | null>; complete_windows?: number; units?: Record<string, string>; windows?: RollingWindow[];
  };
  calendar: {
    state: SectionState; reason?: string; calculation_version?: string; result_hash?: string; coverage_start?: string; coverage_end?: string;
    as_of?: string; monthly?: Bucket[]; quarterly?: Bucket[]; annual?: Bucket[]; year_to_date?: Bucket;
    heatmap?: { year: number; cells: (Bucket | null)[] }[];
  };
  benchmark: BenchmarkSection;
  assumptions: string[];
  definitions: Record<string, string>;
  limitations: string[];
};

const STATES = new Set(["AVAILABLE", "UNAVAILABLE"]);
const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);

/** Fail closed: a body that does not have the contract's shape is refused, never partially rendered. */
export function validatePerformanceView(body: unknown): { ok: true; view: PerformanceView } | { ok: false; reason: string } {
  if (!isRecord(body)) return { ok: false, reason: "PERFORMANCE_BODY_NOT_AN_OBJECT" };
  if (body.schema_version !== "performance-analytics-view-v1") return { ok: false, reason: "PERFORMANCE_SCHEMA_VERSION_UNSUPPORTED" };
  if (typeof body.state !== "string" || !STATES.has(body.state)) return { ok: false, reason: "PERFORMANCE_STATE_INVALID" };
  for (const key of ["drawdown", "rolling", "calendar", "benchmark", "time_mapping", "evidence", "definitions"]) {
    if (!isRecord(body[key])) return { ok: false, reason: `PERFORMANCE_${key.toUpperCase()}_MISSING` };
  }
  for (const key of ["drawdown", "rolling", "calendar", "benchmark"]) {
    const state = (body[key] as Record<string, unknown>).state;
    if (typeof state !== "string" || !STATES.has(state)) return { ok: false, reason: `PERFORMANCE_${key.toUpperCase()}_STATE_INVALID` };
  }
  if (!Array.isArray(body.assumptions) || !Array.isArray(body.limitations)) return { ok: false, reason: "PERFORMANCE_NOTES_MISSING" };
  const benchmark = body.benchmark as Record<string, unknown>;
  if (Array.isArray(benchmark.exposed_metrics) && benchmark.exposed_metrics.length > 0 && benchmark.state !== "AVAILABLE") {
    return { ok: false, reason: "PERFORMANCE_BENCHMARK_METRICS_WITHOUT_EVIDENCE" };
  }
  if (benchmark.state === "AVAILABLE") {
    const chart = benchmark.chart as Record<string, unknown> | undefined;
    if (!isRecord(benchmark.association) || !isRecord(benchmark.verification) || !isRecord(benchmark.metrics)
      || !isRecord(chart) || !Array.isArray(chart.points) || chart.points.length < 2) {
      return { ok: false, reason: "PERFORMANCE_BENCHMARK_EVIDENCE_INCOMPLETE" };
    }
    const exposed = benchmark.exposed_metrics;
    if (!Array.isArray(exposed) || exposed.some((name) => typeof name !== "string" || !(name in (benchmark.metrics as object)))) {
      return { ok: false, reason: "PERFORMANCE_BENCHMARK_EXPOSED_METRIC_MISSING" };
    }
    if (!chart.points.every((point) => isRecord(point) && typeof point.time === "string" && plotNumber(point.strategy as string) !== null
      && plotNumber(point.benchmark as string) !== null)) {
      return { ok: false, reason: "PERFORMANCE_BENCHMARK_CHART_POINT_INVALID" };
    }
  }
  const rolling = body.rolling as Record<string, unknown>;
  if (rolling.state === "AVAILABLE" && !Array.isArray(rolling.windows)) return { ok: false, reason: "PERFORMANCE_ROLLING_WINDOWS_MISSING" };
  const calendar = body.calendar as Record<string, unknown>;
  if (calendar.state === "AVAILABLE" && !Array.isArray(calendar.heatmap)) return { ok: false, reason: "PERFORMANCE_CALENDAR_HEATMAP_MISSING" };
  return { ok: true, view: body as unknown as PerformanceView };
}

export const ROLLING_METRICS = [
  { name: "sharpe", label: "Sharpe", kind: "ratio" },
  { name: "sortino", label: "Sortino", kind: "ratio" },
  { name: "annualized_volatility", label: "Volatility (annualized)", kind: "percent" },
  { name: "total_return", label: "Return (window)", kind: "percent" },
  { name: "max_drawdown", label: "Max drawdown (window)", kind: "percent" },
] as const;
export type RollingMetricName = (typeof ROLLING_METRICS)[number]["name"];

export type RollingPoint = { time: number; endBar: number; date: string; value: string | null; reason: string | null };

/** One metric's series for drawing: the server's text and reason per window; no value is derived here. */
export function rollingSeries(windows: readonly RollingWindow[], metric: string): RollingPoint[] {
  return windows.map((window) => ({
    time: Date.parse(`${window.end_date}T00:00:00Z`) / 1000, endBar: window.end_bar_index, date: window.end_date,
    value: window.metrics[metric] ?? null, reason: window.reasons[metric] ?? null,
  }));
}

/** Presentation-only conversion for drawing; ``null`` (never ``0``) when not a plain finite decimal. */
export function plotNumber(text: string | null | undefined): number | null {
  if (typeof text !== "string" || !/^-?\d+(\.\d+)?$/.test(text)) return null;
  const value = Number(text);
  return Number.isFinite(value) ? value : null;
}

/** Heat-map colour bin 0..4 by |return|; presentation only (the cell always prints the formatted value). */
export function heatBin(value: string | null): number | null {
  const number = plotNumber(value);
  if (number === null) return null;
  const magnitude = Math.abs(number);
  return magnitude < 0.01 ? 0 : magnitude < 0.03 ? 1 : magnitude < 0.06 ? 2 : magnitude < 0.1 ? 3 : 4;
}

export const MONTH_LABELS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"] as const;

/** Plain words for the stable reason codes the backend emits. */
export function reasonText(code: string | null | undefined): string {
  if (!code) return "";
  const known: Record<string, string> = {
    PERIOD_STARTS_BEFORE_COVERAGE: "Starts before the evidence begins",
    PERIOD_ENDS_AFTER_COVERAGE: "Extends past the end of the evidence",
    OBSERVATIONS_BELOW_EXPECTED: "Fewer observations than expected",
    MONTHS_WITHOUT_OBSERVATIONS: "A month inside it has no observation",
    MISSING_PERIODS_IN_BUCKET: "A period is missing",
    NO_OBSERVATIONS: "No observation",
    BAR_GRID_NOT_PROVEN_CONTIGUOUS_DAILY: "Bars are not proven to be a gap-free daily grid",
    NO_SEALED_DATASET_BAR_TIMES_FOR_THIS_EXPERIMENT: "The sealed dataset's bar times are not recorded for this experiment",
    NO_PERSISTED_BENCHMARK_EVIDENCE_FOR_THIS_EXPERIMENT: "No benchmark is persisted for this experiment",
    BENCHMARK_BAR_TIMES_NOT_EXACTLY_ALIGNED_TO_THE_EXPERIMENT: "The benchmark's bar times do not match the experiment's bars exactly",
    BENCHMARK_BAR_COUNT_DIFFERS_FROM_THE_EXPERIMENT: "The benchmark has a different number of bars than the experiment",
    BENCHMARK_BAR_TIMES_DUPLICATED_OR_REVISED_OR_NOT_INCREASING: "The benchmark has a duplicated, revised or out-of-order bar",
    BENCHMARK_QUOTE_CURRENCY_DIFFERS_FROM_THE_DECLARED_CURRENCY: "The benchmark's quote currency differs from the declared currency",
    STRATEGY_QUOTE_CURRENCY_DIFFERS_FROM_THE_DECLARED_CURRENCY: "The strategy instrument's quote currency differs from the declared currency",
    BENCHMARK_DATASET_NOT_SEALED: "The benchmark dataset is not sealed",
    BENCHMARK_OBSERVATION_INTERVAL_NOT_DAILY: "The benchmark observations are not daily",
    NO_SEALED_BENCHMARK_OBSERVATIONS: "No sealed benchmark observation exists",
  };
  if (known[code]) return known[code];
  if (code.startsWith("ASSUMPTIONS_NOT_SUPPLIED:")) return `Not chosen yet: ${code.slice("ASSUMPTIONS_NOT_SUPPLIED:".length).replaceAll("_", " ").replaceAll(",", ", ")}`;
  if (code.startsWith("BENCHMARK_REQUIRES_VERIFIED_DAILY_TIME_MAPPING:")) return `Needs a verified daily time mapping: ${reasonText(code.slice("BENCHMARK_REQUIRES_VERIFIED_DAILY_TIME_MAPPING:".length))}`;
  if (code.startsWith("TIME_MAPPING_UNAVAILABLE:")) return reasonText(code.slice("TIME_MAPPING_UNAVAILABLE:".length));
  return code.replaceAll("_", " ").toLowerCase();
}

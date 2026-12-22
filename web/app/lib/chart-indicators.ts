/**
 * Market Chart indicators: the request the reader builds, and the contract of what the server returns.
 *
 * Nothing here computes an indicator. Every value is the backend's exact decimal text
 * (technical_indicators_v1); a response that breaks the contract, or that was calculated for other candles
 * than the ones on screen, is refused as a whole. A missing value stays missing and keeps its reason.
 *
 * Periods are the reader's display choices. The numbers below are visible form presets, not server defaults:
 * nothing is calculated until an indicator is ticked.
 */

export type IndicatorKind = "sma" | "ema" | "bollinger" | "vwap" | "rsi" | "macd" | "atr";
type Field = { name: string; label: string; preset: string };
export type IndicatorOption = {
  kind: IndicatorKind; label: string; full: string; hint: string; fields: readonly Field[];
  /** Drawn over the candles, or in its own pane below them (a different unit). */
  pane: "price" | "own"; lines: readonly string[];
};

export const INDICATOR_OPTIONS: readonly IndicatorOption[] = [
  { kind: "sma", label: "SMA", full: "Simple moving average", hint: "Average close of the last candles. Smooths the price.", fields: [{ name: "sma_n", label: "period", preset: "20" }], pane: "price", lines: ["sma"] },
  { kind: "ema", label: "EMA", full: "Exponential moving average", hint: "Average that gives recent candles more weight.", fields: [{ name: "ema_n", label: "period", preset: "20" }], pane: "price", lines: ["ema"] },
  { kind: "bollinger", label: "Bollinger", full: "Bollinger bands", hint: "A band around the average. Wider when the price moves more.", fields: [{ name: "bb_n", label: "period", preset: "20" }, { name: "bb_k", label: "deviations", preset: "2" }], pane: "price", lines: ["middle", "upper", "lower"] },
  { kind: "vwap", label: "VWAP", full: "Session volume-weighted average price", hint: "Average price weighted by volume, restarted each UTC day. Needs candles below one day.", fields: [], pane: "price", lines: ["vwap"] },
  { kind: "rsi", label: "RSI", full: "Relative strength index (Wilder)", hint: "Strength of recent rises against falls, from 0 to 100.", fields: [{ name: "rsi_n", label: "period", preset: "14" }], pane: "own", lines: ["rsi"] },
  { kind: "macd", label: "MACD", full: "Moving average convergence divergence", hint: "Distance between a fast and a slow average.", fields: [{ name: "macd_fast", label: "fast", preset: "12" }, { name: "macd_slow", label: "slow", preset: "26" }, { name: "macd_signal", label: "signal", preset: "9" }], pane: "own", lines: ["macd", "signal", "histogram"] },
  { kind: "atr", label: "ATR", full: "Average true range (Wilder)", hint: "Average size of a candle's price range.", fields: [{ name: "atr_n", label: "period", preset: "14" }], pane: "own", lines: ["atr"] },
];

export const MIN_PERIOD = 2;
export const MAX_PERIOD = 200;
export const MAX_MULTIPLIER = 10;

export const indicatorOption = (kind: string): IndicatorOption | undefined => INDICATOR_OPTIONS.find((option) => option.kind === kind);

type Raw = Record<string, string | string[] | undefined>;

export type IndicatorSelection = {
  /** Canonical request keys, e.g. ``macd:12,26,9``. */
  specs: string[];
  selected: IndicatorKind[];
  /** What each form field shows: the reader's text, else the preset. */
  fields: Record<string, string>;
  notices: string[];
  /** The page query that reproduces this selection; empty when nothing is ticked. */
  query: [string, string][];
};

/** The page's own query parameters for indicators, so a form can leave them out of its hidden fields. */
export const INDICATOR_QUERY_KEYS: ReadonlySet<string> = new Set(["ind", ...INDICATOR_OPTIONS.flatMap((option) => option.fields.map((field) => field.name))]);

const single = (raw: Raw, name: string): string | undefined => {
  const value = raw[name];
  return Array.isArray(value) ? value[0] : value;
};

/** An indicator with a missing or invalid parameter is not requested at all, and the reader is told. */
export function parseIndicatorSelection(raw: Raw | undefined): IndicatorSelection {
  const source = raw ?? {};
  const wanted = new Set([source.ind ?? []].flat());
  const result: IndicatorSelection = { specs: [], selected: [], fields: {}, notices: [], query: [] };
  for (const option of INDICATOR_OPTIONS) {
    for (const field of option.fields) result.fields[field.name] = single(source, field.name) ?? field.preset;
    if (!wanted.delete(option.kind)) continue;
    result.selected.push(option.kind);
    result.query.push(["ind", option.kind]);
    const values = option.fields.map((field) => single(source, field.name)?.trim() ?? "");
    option.fields.forEach((field, index) => result.query.push([field.name, values[index]]));
    const bad = option.fields.find((field, index) => field.name === "bb_k"
      ? !/^[0-9]{1,2}(\.[0-9]{1,2})?$/.test(values[index]) || Number(values[index]) <= 0 || Number(values[index]) > MAX_MULTIPLIER
      : !/^[1-9][0-9]{0,3}$/.test(values[index]) || Number(values[index]) < MIN_PERIOD || Number(values[index]) > MAX_PERIOD);
    if (bad) {
      result.notices.push(bad.name === "bb_k"
        ? `${option.label} not calculated: deviations must be above 0 and at most ${MAX_MULTIPLIER}, with at most 2 decimals.`
        : `${option.label} not calculated: ${bad.label} must be a whole number from ${MIN_PERIOD} to ${MAX_PERIOD}.`);
    } else if (option.kind === "macd" && Number(values[0]) >= Number(values[1])) {
      result.notices.push("MACD not calculated: the fast period must be shorter than the slow period.");
    } else {
      const canonical = option.kind === "bollinger" && values[1].includes(".") ? [values[0], values[1].replace(/0+$/, "").replace(/\.$/, "")] : values;
      canonical.forEach((value, index) => { canonical[index] = value.replace(/^0+(?=\d)/, ""); });
      result.specs.push(canonical.length ? `${option.kind}:${canonical.join(",")}` : option.kind);
    }
  }
  if (wanted.size > 0) result.notices.push("An unknown indicator in the address was ignored.");
  return result;
}

export type UnavailableRange = { first_open_at: string; last_open_at: string; candles: number; reason: string };
export type IndicatorLine = { name: string; values: (string | null)[]; unavailable: UnavailableRange[] };
export type Indicator = {
  key: string; kind: IndicatorKind; parameters: Record<string, string>; state: "AVAILABLE" | "UNAVAILABLE"; lines: IndicatorLine[];
};
export type ChartIndicators = {
  state: "AVAILABLE" | "UNAVAILABLE"; version: string; indicator_version: string; provenance: "CALCULATED";
  series: { manifest_hash: string; dataset_version_id: string; tier_ceiling: string; label: string };
  timeframe: string; end: string | null; value_scale: number; rounding: string;
  calculation: {
    first_candle_open_at: string | null; last_candle_open_at: string | null; candles: number; starts_at_series_start: boolean;
    gaps: number; partial_candles_used: number; candles_sha256: string; session: string | null;
  };
  open_at: string[]; indicators: Indicator[]; limitations: string[];
};

/** What the response has to describe: the frame, timeframe, candles and indicators on this page. */
export type IndicatorExpectation = { manifestHash: string; timeframe: string; openAt: readonly string[]; specs: readonly string[] };

const REASONS: Record<string, string> = {
  WARM_UP: "Warming up: not enough candles yet",
  WARM_UP_AFTER_GAP: "Warming up again after a missing candle",
  NO_PRICE_CHANGE: "Undefined: the price did not move",
  SESSION_UNKNOWN: "The market's session is unknown",
  INTRADAY_BARS_REQUIRED: "Needs candles shorter than one day",
  SESSION_START_MISSING: "The session's first candle is missing",
  SESSION_HAS_GAP: "A candle of this session is missing",
  NO_SESSION_VOLUME: "No volume traded in this session yet",
};
export const indicatorReason = (code: string): string => REASONS[code] ?? `Unavailable (${code})`;

const isRecord = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null && !Array.isArray(value);
const DECIMAL = /^-?\d+(\.\d+)?$/;
const TOP_KEYS = "calculation,end,indicator_version,indicators,limitations,open_at,provenance,rounding,series,state,timeframe,value_scale,version";
const sortedKeys = (value: Record<string, unknown>) => Object.keys(value).sort().join(",");

function lineError(line: unknown, name: string, times: number[]): string | null {
  if (!isRecord(line) || line.name !== name || !Array.isArray(line.values) || !Array.isArray(line.unavailable)) return "INDICATOR_LINE_INVALID";
  if (line.values.length !== times.length) return "INDICATOR_LINE_LENGTH_DIFFERS_FROM_CANDLES";
  if (!line.values.every((value) => value === null || (typeof value === "string" && DECIMAL.test(value)))) return "INDICATOR_VALUE_NOT_A_DECIMAL";
  // Every missing value is explained by exactly one range, and no range covers a value.
  let index = 0;
  for (const range of line.unavailable) {
    if (!isRecord(range) || typeof range.reason !== "string" || !range.reason || !Number.isInteger(range.candles) || (range.candles as number) < 1) return "INDICATOR_RANGE_INVALID";
    while (index < times.length && line.values[index] !== null) index += 1;
    const last = index + (range.candles as number) - 1;
    if (last >= times.length || times[index] !== Date.parse(String(range.first_open_at)) || times[last] !== Date.parse(String(range.last_open_at))) return "INDICATOR_RANGE_DOES_NOT_MATCH_CANDLES";
    for (; index <= last; index += 1) if (line.values[index] !== null) return "INDICATOR_RANGE_COVERS_A_VALUE";
  }
  return line.values.slice(index).every((value) => value !== null) ? null : "INDICATOR_VALUE_MISSING_WITHOUT_A_REASON";
}

/** Refuses a body that breaks the contract or describes anything but the expected candles and indicators. */
export function validateChartIndicators(body: unknown, expected: IndicatorExpectation): { ok: true; view: ChartIndicators } | { ok: false; reason: string } {
  const refuse = (reason: string) => ({ ok: false as const, reason });
  if (!isRecord(body)) return refuse("INDICATORS_BODY_NOT_AN_OBJECT");
  if (body.version !== "chart-indicators-v1" || body.indicator_version !== "technical-indicators-v1") return refuse("INDICATORS_VERSION_UNSUPPORTED");
  // A closed key set: a score, rating or signal field can never ride along unnoticed.
  if (sortedKeys(body) !== TOP_KEYS || body.provenance !== "CALCULATED") return refuse("INDICATORS_FIELDS_UNEXPECTED");
  const { series, calculation } = body;
  if (!isRecord(series) || series.manifest_hash !== expected.manifestHash || typeof series.dataset_version_id !== "string" || typeof series.tier_ceiling !== "string"
    || body.timeframe !== expected.timeframe) return refuse("INDICATORS_SOURCE_DIFFERS_FROM_CHART");
  if (!isRecord(calculation) || !/^[0-9a-f]{64}$/.test(String(calculation.candles_sha256)) || !Number.isInteger(calculation.candles)
    || !Number.isInteger(calculation.gaps) || !Number.isInteger(calculation.partial_candles_used)
    || typeof calculation.starts_at_series_start !== "boolean" || !(calculation.session === null || typeof calculation.session === "string")) return refuse("INDICATORS_CALCULATION_IDENTITY_INVALID");
  if (!Number.isInteger(body.value_scale) || typeof body.rounding !== "string" || !Array.isArray(body.limitations)
    || !body.limitations.every((item) => typeof item === "string")) return refuse("INDICATORS_NOTES_MISSING");
  const times = expected.openAt.map((at) => Date.parse(at));
  if (!Array.isArray(body.open_at) || body.open_at.length !== times.length || !body.open_at.every((at, index) => Date.parse(String(at)) === times[index])) return refuse("INDICATORS_CANDLES_DIFFER_FROM_CHART");
  if (body.state !== (times.length ? "AVAILABLE" : "UNAVAILABLE")) return refuse("INDICATORS_STATE_INVALID");
  if (!Array.isArray(body.indicators) || body.indicators.length !== expected.specs.length) return refuse("INDICATORS_DIFFER_FROM_REQUEST");
  for (const [index, item] of body.indicators.entries()) {
    const option = isRecord(item) ? indicatorOption(String(item.kind)) : undefined;
    if (!isRecord(item) || !option || item.key !== expected.specs[index] || sortedKeys(item) !== "key,kind,lines,parameters,state" || !isRecord(item.parameters)
      || [option.kind, ...Object.values(item.parameters)].join(",").replace(",", ":") !== item.key) return refuse("INDICATORS_DIFFER_FROM_REQUEST");
    if (!Array.isArray(item.lines) || item.lines.length !== option.lines.length) return refuse("INDICATOR_LINE_INVALID");
    for (const [at, name] of option.lines.entries()) {
      const error = lineError(item.lines[at], name, times);
      if (error) return refuse(error);
    }
    const some = (item.lines as IndicatorLine[]).some((line) => line.values.some((value) => value !== null));
    if (item.state !== (some ? "AVAILABLE" : "UNAVAILABLE")) return refuse("INDICATORS_STATE_INVALID");
  }
  return { ok: true, view: body as unknown as ChartIndicators };
}

/**
 * Whether a drawn line may continue from each point to the next one: only between two values on neighbouring
 * candles. A line is never drawn through a missing value or a missing candle.
 */
export function segmentLeavesPoint(values: readonly (string | null)[], openAt: readonly string[], stepSeconds: number | null): boolean[] {
  return values.map((value, index) => index + 1 >= values.length || (value !== null && values[index + 1] !== null
    && (stepSeconds === null || Date.parse(openAt[index + 1]) - Date.parse(openAt[index]) === stepSeconds * 1000)));
}

/** "MACD 12, 26, 9" */
export function indicatorTitle(indicator: Pick<Indicator, "kind" | "parameters">): string {
  const values = Object.values(indicator.parameters);
  return `${indicatorOption(indicator.kind)?.label ?? indicator.kind}${values.length ? ` ${values.join(", ")}` : ""}`;
}

/** Why the line has no value at this candle, or ``null`` when it has one. */
export function lineReasonAt(line: IndicatorLine, openAt: string): string | null {
  const at = Date.parse(openAt);
  const range = line.unavailable.find((item) => at >= Date.parse(item.first_open_at) && at <= Date.parse(item.last_open_at));
  return range ? indicatorReason(range.reason) : null;
}

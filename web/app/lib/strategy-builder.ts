import { dec, isObj } from "./rebalance";

/** Strategy builder: turns the form into the rule document of the server and checks the answer. Nothing is calculated here. */

type Signal = { label: string; lengths: readonly string[]; meaning: string };
/** What a condition can look at. The names and lengths are those of the server's FEATURES_V1; the test compares them. */
export const SIGNALS = {
  close: { label: "Closing price", lengths: [], meaning: "The last price of the candle." },
  open: { label: "Opening price", lengths: [], meaning: "The first price of the candle." },
  high: { label: "High of the candle", lengths: [], meaning: "The highest price inside the candle." },
  low: { label: "Low of the candle", lengths: [], meaning: "The lowest price inside the candle." },
  volume: { label: "Volume", lengths: [], meaning: "The amount traded inside the candle." },
  sma: { label: "Average price", lengths: ["length"], meaning: "The mean of the last closing prices." },
  ema: { label: "Fast-reacting average", lengths: ["length"], meaning: "An exponential average: recent closes count more." },
  return_percent: { label: "Price change (%)", lengths: ["length"], meaning: "The close against the close that many candles earlier." },
  efficiency_percent: { label: "Straightness of the move (%)", lengths: ["length"], meaning: "100 is a straight line. 0 means that the price moved a lot and went nowhere." },
  highest: { label: "Highest price before", lengths: ["length"], meaning: "The highest high of the candles before this one." },
  lowest: { label: "Lowest price before", lengths: ["length"], meaning: "The lowest low of the candles before this one." },
  channel_percent: { label: "Place in the range (%)", lengths: ["length"], meaning: "0 is the lowest low of the last candles, 100 the highest high." },
  zscore: { label: "Distance from the average", lengths: ["length"], meaning: "In standard deviations: −2 is unusually far below the average." },
  rsi: { label: "RSI", lengths: ["length"], meaning: "0 to 100. Low after falls, high after rises." },
  autocorrelation: { label: "Do moves continue?", lengths: ["length"], meaning: "−1 to 1. Above 0, a rise was more often followed by a rise." },
  volatility_percent: { label: "Size of moves (%)", lengths: ["length"], meaning: "How much the price usually changes from one candle to the next." },
  volatility_ratio: { label: "Restlessness against usual", lengths: ["length", "long_length"], meaning: "Below 1, the market is calmer than over the longer time." },
  atr_percent: { label: "Average range (%)", lengths: ["length"], meaning: "The usual distance between high and low, as a part of the price." },
  volume_ratio: { label: "Volume against usual", lengths: ["length"], meaning: "2 means twice the mean volume of the candles before." },
  hour_utc: { label: "Hour (UTC)", lengths: [], meaning: "0 to 23, when the candle closes." },
  weekday_utc: { label: "Weekday", lengths: [], meaning: "0 is Monday and 6 is Sunday, when the candle closes (UTC)." },
  day_of_month_utc: { label: "Day of the month", lengths: [], meaning: "1 to 31, when the candle closes (UTC)." },
} as const satisfies Record<string, Signal>;
export type SignalName = keyof typeof SIGNALS;
export const signalOf = (name: string): Signal | null => (name in SIGNALS ? SIGNALS[name as SignalName] : null);
const BAR_FIELDS = new Set(["open", "high", "low", "close", "volume"]);

export const COMPARISONS = [
  [">", "is above"], ["<", "is below"], ["crosses_above", "rises above"], ["crosses_below", "falls below"], [">=", "is at least"], ["<=", "is at most"],
] as const;

/** ``what`` is a signal or "number"; ``first`` and ``second`` are its lengths, or ``first`` the number. Text, exactly as typed. */
export type Side = { what: string; first: string; second: string };
export type Condition = { left: Side; op: string; right: Side };
export type RuleForm = { join: "all" | "any"; conditions: Condition[] };
export const SLOTS = ["long_entry", "long_exit", "short_entry", "short_exit"] as const;
export type Slot = (typeof SLOTS)[number];

export type BuilderForm = Record<Slot, RuleForm> & {
  series: string; timeframe: string; shorts: boolean;
  stop_loss_percent: string; take_profit_percent: string; trailing_stop_percent: string; max_holding_bars: string; cooldown_bars: string;
  sizing: "share" | "risk"; share_percent: string; risk_percent: string;
  capital: string; check_percent: string;
  fee_percent: string; half_spread_percent: string; slippage_percent: string; long_carry_percent_per_year: string; short_carry_percent_per_year: string;
};

const side = (what: string, first = "", second = ""): Side => ({ what, first, second });
const when = (left: Side, op: string, right: Side): Condition => ({ left, op, right });
const rule = (...conditions: Condition[]): RuleForm => ({ join: "all", conditions });
export const EMPTY_CONDITION: Condition = when(side("close"), ">", side("sma"));

const REST = { stop_loss_percent: "", take_profit_percent: "", trailing_stop_percent: "", max_holding_bars: "", cooldown_bars: "0" };
type Rules = Record<Slot, RuleForm> & typeof REST & { shorts: boolean };
/** Starting points show how rules are built. They carry no costs and no amounts, and none is a recommendation. */
export const EXAMPLES: readonly { id: string; label: string; rules: Rules }[] = [
  { id: "trend", label: "Follow the trend", rules: { ...REST, shorts: false,
    long_entry: rule(when(side("sma", "20"), "crosses_above", side("sma", "50"))), long_exit: rule(when(side("sma", "20"), "<", side("sma", "50"))),
    short_entry: rule(when(side("sma", "20"), "crosses_below", side("sma", "50"))), short_exit: rule(when(side("sma", "20"), ">", side("sma", "50"))) } },
  { id: "breakout", label: "Buy a new high", rules: { ...REST, shorts: false,
    long_entry: rule(when(side("close"), ">", side("highest", "20"))), long_exit: rule(when(side("close"), "<", side("lowest", "10"))),
    short_entry: rule(when(side("close"), "<", side("lowest", "20"))), short_exit: rule(when(side("close"), ">", side("highest", "10"))) } },
  { id: "dip", label: "Buy a dip", rules: { ...REST, shorts: false,
    long_entry: rule(when(side("close"), ">", side("sma", "100")), when(side("rsi", "14"), "<", side("number", "35"))), long_exit: rule(when(side("rsi", "14"), ">", side("number", "55"))),
    short_entry: rule(when(side("close"), "<", side("sma", "100")), when(side("rsi", "14"), ">", side("number", "65"))), short_exit: rule(when(side("rsi", "14"), "<", side("number", "45"))) } },
];

export function emptyBuilder(series: string, timeframe: string): BuilderForm {
  return {
    ...EXAMPLES[0].rules, series, timeframe, sizing: "share", share_percent: "", risk_percent: "", capital: "", check_percent: "",
    fee_percent: "", half_spread_percent: "", slippage_percent: "", long_carry_percent_per_year: "", short_carry_percent_per_year: "",
  };
}

/** A percentage as a part of 1, exactly: "12.5" is "0.125". Anything that is not a plain number is passed on, so the server names it. */
export function partOfOne(percent: string): string {
  const match = /^(\d{1,12})(?:\.(\d+))?$/.exec(percent);
  if (!match) return percent;
  const digits = match[1].padStart(3, "0");
  const text = `${digits.slice(0, -2)}.${digits.slice(-2)}${match[2] ?? ""}`;
  return text.replace(/^0+(?=\d)/, "").replace(/\.?0+$/, "") || "0";
}

export type BuilderRequest = { body: Record<string, unknown>; words: Record<string, string> };

/** The form as the request body. Several values in one field, separated by commas, become a parameter; ``words`` names every generated name. */
export function buildStrategyRequest(form: BuilderForm, chosen?: Record<string, string>): BuilderRequest {
  const parameters: Record<string, { type: "integer" | "decimal"; values: string[] }> = {};
  const words: Record<string, string> = {};
  const features: Record<string, Record<string, unknown>> = {};
  const used: Record<string, string> = {};
  const value = (typed: string, type: "integer" | "decimal", label: string, change = (text: string) => text): unknown => {
    const values = typed.split(",").map((text) => text.trim()).filter(Boolean).map(change);
    if (values.length < 2) return values[0] ?? null;
    const name = `v${Object.keys(parameters).length + 1}`;
    parameters[name] = { type, values };
    words[name] = label;
    return `$${name}`;
  };
  const operand = (item: Side): unknown => {
    if (item.what === "number") return value(item.first, "decimal", "Number");
    const signal = signalOf(item.what);
    if (!signal || BAR_FIELDS.has(item.what)) return item.what;
    // The same signal with the same typed values is one signal, so its values change together in every rule.
    const typed = [item.first, item.second].map((text) => text.split(",").map((part) => part.trim()).filter(Boolean).join(","));
    const key = JSON.stringify([item.what, ...typed]);
    if (used[key]) return used[key];
    const use = { kind: item.what, ...Object.fromEntries(signal.lengths.map((length, i) => [length, value(typed[i], "integer", i === 0 ? signal.label : `${signal.label}, longer`)])) };
    const name = `f${Object.keys(features).length + 1}`;
    used[key] = name;
    features[name] = use;
    words[name] = signal.label;
    return name;
  };
  const ruleOf = (slot: Slot): unknown => {
    if (slot.startsWith("short") && !form.shorts) return null;
    const parts = form[slot].conditions.map((item) => ({ left: operand(item.left), op: item.op, right: operand(item.right) }));
    return parts.length === 0 ? null : parts.length === 1 ? parts[0] : { [form[slot].join]: parts };
  };
  const rules = Object.fromEntries(SLOTS.map((slot) => [slot, ruleOf(slot)]));
  const exits = {
    stop_loss_percent: value(form.stop_loss_percent, "decimal", "Stop loss"), take_profit_percent: value(form.take_profit_percent, "decimal", "Profit target"),
    trailing_stop_percent: value(form.trailing_stop_percent, "decimal", "Trailing stop"), max_holding_bars: value(form.max_holding_bars, "integer", "Longest holding time"),
  };
  const sizing = form.sizing === "share"
    ? { kind: "fraction", fraction: value(form.share_percent, "decimal", "Part of the account", partOfOne) }
    : { kind: "risk", risk_percent: value(form.risk_percent, "decimal", "Risk per trade"), max_fraction: "1" };
  const cooldown = value(form.cooldown_bars, "integer", "Pause after a trade");
  const text = (typed: string) => typed.trim() || undefined;
  return {
    words,
    body: {
      series: form.series || undefined, timeframe: form.timeframe || undefined, capital: text(form.capital), check_percent: text(form.check_percent),
      costs: {
        fee_percent: text(form.fee_percent), half_spread_percent: text(form.half_spread_percent), slippage_percent: text(form.slippage_percent),
        long_carry_percent_per_year: text(form.long_carry_percent_per_year),
        short_carry_percent_per_year: form.shorts ? text(form.short_carry_percent_per_year) : "0", // never used: these rules hold no short position
      },
      strategy: { schema: "rule-strategy-v1", name: "Builder", note: "", features, ...rules, exits, cooldown_bars: cooldown, sizing, parameters, constraints: [] },
      ...(chosen ? { chosen } : {}),
    },
  };
}

/** A part of 1 as a percentage, exactly: "0.125" is "12.5". The reverse of ``partOfOne``. */
export function percentOf(part: string): string {
  const match = /^(\d+)(?:\.(\d+))?$/.exec(part);
  if (!match) return part;
  const digits = (match[2] ?? "").padEnd(2, "0");
  const text = `${match[1]}${digits.slice(0, 2)}.${digits.slice(2)}`;
  return text.replace(/^0+(?=\d)/, "").replace(/\.?0*$/, (end) => (end.startsWith(".") ? "" : end));
}

/** The form of a stored request, so that it can be changed and tested again; null when the form cannot show these rules. */
export function builderFormOf(request: unknown): BuilderForm | null {
  if (!isObj(request) || !isObj(request.strategy) || !isObj(request.costs)) return null;
  const { strategy, costs } = request;
  const { features, parameters, exits, sizing } = strategy;
  if (!isObj(features) || !isObj(parameters) || !isObj(exits) || !isObj(sizing) || (Array.isArray(strategy.constraints) && strategy.constraints.length > 0)) return null;
  let known = true;
  const typed = (raw: unknown, change = (text: string) => text): string => {
    if (raw === null || raw === undefined) return "";
    if (typeof raw !== "string") { known = false; return ""; }
    if (!raw.startsWith("$")) return change(raw);
    const parameter = parameters[raw.slice(1)];
    if (isObj(parameter) && texts(parameter.values)) return parameter.values.map(change).join(", ");
    known = false;
    return "";
  };
  const sideOf = (raw: unknown): Side => {
    if (typeof raw !== "string") { known = false; return side("number"); }
    if (BAR_FIELDS.has(raw)) return side(raw);
    const use = features[raw];
    if (!isObj(use)) return side("number", typed(raw));
    const signal = signalOf(String(use.kind));
    if (!signal) { known = false; return side("number"); }
    return side(String(use.kind), ...signal.lengths.map((length) => typed(use[length])));
  };
  const ruleOf = (raw: unknown): RuleForm => {
    if (raw === null) return rule();
    const join = isObj(raw) && Array.isArray(raw.any) ? "any" : "all";
    const parts: unknown[] = isObj(raw) && Array.isArray(raw[join]) ? (raw[join] as unknown[]) : [raw];
    return { join, conditions: parts.map((part) => {
      if (isObj(part) && typeof part.op === "string") return when(sideOf(part.left), part.op, sideOf(part.right));
      known = false;
      return EMPTY_CONDITION;
    }) };
  };
  const text = (raw: unknown) => (typeof raw === "string" ? raw : "");
  const shorts = strategy.short_entry !== null;
  const form: BuilderForm = {
    ...emptyBuilder(text(request.series), text(request.timeframe)), shorts,
    long_entry: ruleOf(strategy.long_entry), long_exit: ruleOf(strategy.long_exit), ...(shorts ? { short_entry: ruleOf(strategy.short_entry), short_exit: ruleOf(strategy.short_exit) } : {}),
    stop_loss_percent: typed(exits.stop_loss_percent), take_profit_percent: typed(exits.take_profit_percent), trailing_stop_percent: typed(exits.trailing_stop_percent),
    max_holding_bars: typed(exits.max_holding_bars), cooldown_bars: typed(strategy.cooldown_bars),
    sizing: sizing.kind === "risk" ? "risk" : "share", share_percent: typed(sizing.fraction, percentOf), risk_percent: typed(sizing.risk_percent),
    capital: text(request.capital), check_percent: text(request.check_percent),
    fee_percent: text(costs.fee_percent), half_spread_percent: text(costs.half_spread_percent), slippage_percent: text(costs.slippage_percent),
    long_carry_percent_per_year: text(costs.long_carry_percent_per_year), short_carry_percent_per_year: shorts ? text(costs.short_carry_percent_per_year) : "",
  };
  return known ? form : null;
}

export type Measures = Record<string, string | number | null>;
export type StrategyTest = {
  version: string; authority: string; strategy_hash: string; variant_hash: string; words: Record<Slot, string>;
  data: { label: string; market: string; timeframe: string; tier_ceiling: string; candles: number; warm_up: number; gaps: number; partial_candles: number; candles_sha256: string;
    build_from: string; build_to: string; check_from: string | null; check_to: string | null };
  chosen: Record<string, string>; versions: { point: Record<string, string>; net_return: string; max_drawdown: string; trades: number; sharpe: string | null }[];
  build: Measures; build_hold: Measures; check: Measures | null; check_hold: Measures | null;
  years: [number, string][]; exits: Record<string, number>; curve: { at: string; strategy: string; hold: string }[];
  trades: { direction: "LONG" | "SHORT"; opened_at: string; closed_at: string; entry_price: string; exit_price: string; net: string; candles: number; exit_reason: string }[];
  notes: string[]; limitations: string[];
};

const PRICE = /^\d+(\.\d+)?$/;
export const texts = (value: unknown): value is string[] => Array.isArray(value) && value.every((item) => typeof item === "string");
export const measures = (value: unknown): value is Measures => isObj(value) && dec(value.net_return) && dec(value.max_drawdown) && dec(value.net_profit)
  && typeof value.trades === "number" && typeof value.bars === "number" && Object.values(value).every((item) => item === null || typeof item === "number" || dec(item));

/** Refuses an answer that is not research only, whose parts do not belong together, or that lacks its limits. */
export function validateStrategyTest(body: unknown): { ok: true; value: StrategyTest } | { ok: false; reason: string } {
  if (!isObj(body) || !isObj(body.data) || !isObj(body.words) || !isObj(body.chosen) || !isObj(body.exits)) return { ok: false, reason: "TEST_BODY_INVALID" };
  if (body.authority !== "RESEARCH_ONLY") return { ok: false, reason: "TEST_CLAIMS_AUTHORITY" };
  if (!measures(body.build) || !measures(body.build_hold) || body.build.bars !== body.build_hold.bars) return { ok: false, reason: "TEST_RESULT_INVALID" };
  if (body.check === null ? body.check_hold !== null : !measures(body.check) || !measures(body.check_hold) || body.check.bars !== body.check_hold.bars) return { ok: false, reason: "TEST_CHECK_INVALID" };
  if (Object.values(body.exits).reduce((sum: number, count) => sum + Number(count), 0) !== body.build.trades) return { ok: false, reason: "TEST_TRADES_DO_NOT_ADD_UP" };
  const chosen = JSON.stringify(body.chosen);
  const listed = Array.isArray(body.versions) ? body.versions.filter((row) => isObj(row) && dec(row.net_return) && dec(row.max_drawdown) && JSON.stringify(row.point) === chosen) : [];
  if (listed.length !== 1 || (listed[0] as Measures).net_return !== body.build.net_return) return { ok: false, reason: "TEST_VERSION_MISMATCH" };
  if (!Array.isArray(body.curve) || !body.curve.length || !body.curve.every((p) => isObj(p) && typeof p.at === "string" && dec(p.strategy) && dec(p.hold))) return { ok: false, reason: "TEST_CURVE_INVALID" };
  if (!Array.isArray(body.trades) || !body.trades.every((t) => isObj(t) && dec(t.net) && PRICE.test(String(t.entry_price)) && PRICE.test(String(t.exit_price)))) return { ok: false, reason: "TEST_TRADE_INVALID" };
  if (!texts(body.notes) || !texts(body.limitations) || !body.limitations.length) return { ok: false, reason: "TEST_LIMITATIONS_MISSING" };
  return { ok: true, value: body as unknown as StrategyTest };
}

/** Generated names (f1, v2) in a server message, in the words of the form. */
export const readable = (text: string, words: Record<string, string>): string => text.replace(/\$?\b([fv]\d+)\b/g, (found, name: string) => (words[name] ? `“${words[name]}”` : found));

/** A rule in words, with the names of the server's signals and the values of the shown version. */
export function ruleWords(text: string, point: Record<string, string>): string {
  const values = text.replace(/\$(v\d+)/g, (found, name: string) => point[name] ?? found);
  return values.replace(/\b([a-z_]+)(?:\(([^)]*)\))?/g, (found, name: string, lengths?: string) => {
    const signal = signalOf(name);
    return signal && (lengths || signal.lengths.length === 0) ? `${signal.label}${lengths ? ` (${lengths})` : ""}` : found;
  });
}

export const EXIT_WORDS: Record<string, string> = {
  SIGNAL: "Closing rule", STOP_LOSS: "Stop loss", TRAILING_STOP: "Trailing stop", TAKE_PROFIT: "Profit target", HOLDING_TIME: "Longest time", DATA_GAP: "Missing candles", WINDOW_END: "End of the part",
};

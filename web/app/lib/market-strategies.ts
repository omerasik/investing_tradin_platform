import { dec, isObj } from "./rebalance";
import { measures, partOfOne, percentOf, texts, type Measures, type StrategyTest } from "./strategy-builder";

/** Strategies over several markets: turns the form into the declaration of the server and checks the answer. Nothing is calculated here. */

export const MAX_MARKETS = 12; // the server's MAX_MARKETS_HERE_V1; the test compares them
/** What markets can be ranked by: signals of the server without a price scale, so that markets can be compared. */
export const SCORES = ["return_percent", "efficiency_percent", "channel_percent", "zscore", "rsi", "volatility_percent", "volume_ratio"] as const;

const COSTS = ["fee_percent", "half_spread_percent", "slippage_percent", "long_carry_percent_per_year", "short_carry_percent_per_year"] as const;
type Fields = Record<
  "timeframe" | "score_length" | "long_count" | "long_keep" | "short_count" | "short_keep" | "average_length" | "volatility_length" | "every_bars" | "minimum_markets"
  | "pair_length" | "enter_at" | "leave_at" | "give_up_at" | "max_holding_bars" | "invested_percent" | "capital" | "check_percent" | (typeof COSTS)[number], string>;
export type MarketsForm = Fields & { markets: string[]; kind: "rotation" | "pair"; score: string; prefer: "highest" | "lowest"; shorts: boolean; weighting: "equal" | "inverse_volatility" };

/** Starting values show how the rules are built. They carry no costs and no amounts, and none is a recommendation. */
export function emptyMarketsForm(): MarketsForm {
  return {
    markets: [], timeframe: "", kind: "rotation", score: "return_percent", score_length: "30", prefer: "highest", long_count: "2", long_keep: "3", shorts: false, short_count: "", short_keep: "",
    average_length: "", weighting: "equal", volatility_length: "", every_bars: "7", minimum_markets: "4", pair_length: "30", enter_at: "2", leave_at: "0.5", give_up_at: "", max_holding_bars: "",
    invested_percent: "", capital: "", check_percent: "", fee_percent: "", half_spread_percent: "", slippage_percent: "", long_carry_percent_per_year: "", short_carry_percent_per_year: "",
  };
}

/** The form as the request body. A field that is not filled in is sent as missing, so that the server asks for it by name. */
export function buildMarketsRequest(form: MarketsForm): Record<string, unknown> {
  const text = (typed: string) => typed.trim() || undefined;
  const value = (typed: string) => typed.trim() || null;
  const rotation = form.kind === "rotation";
  const average = rotation ? value(form.average_length) : null;
  const side = (count: string, keep: string, op: string) => ({ count: value(count), keep: value(keep), only_if: average === null ? null : { left: "close", op, right: "average" } });
  const rules = rotation ? {
    features: { score: { kind: form.score, length: value(form.score_length) }, ...(average === null ? {} : { average: { kind: "sma", length: average } }) },
    score: { feature: "score", prefer: form.prefer },
    long: side(form.long_count, form.long_keep, ">"), short: form.shorts ? side(form.short_count, form.short_keep, "<") : null,
    weighting: form.weighting === "equal" ? { kind: "equal" } : { kind: "inverse_volatility", length: value(form.volatility_length) },
    rebalance: { every_bars: value(form.every_bars), offset_bars: "0" }, minimum_markets: value(form.minimum_markets), // the answer also shows other first days
  } : { length: value(form.pair_length), enter_at: value(form.enter_at), leave_at: value(form.leave_at), give_up_at: value(form.give_up_at), max_holding_bars: value(form.max_holding_bars) };
  const costs = Object.fromEntries(COSTS.map((key) => [key, text(form[key])]));
  if (rotation && !form.shorts) costs.short_carry_percent_per_year = "0"; // never used: this rotation holds no short position
  return {
    markets: form.markets, timeframe: text(form.timeframe), capital: text(form.capital), check_percent: text(form.check_percent), costs,
    strategy: { schema: "multi-market-strategy-v1", kind: form.kind, name: "", note: "", invested: partOfOne(form.invested_percent.trim()) || null, ...rules },
  };
}

/** The form of a stored request, so that it can be changed and tested again; null when the form cannot show these rules. */
export function marketsFormOf(request: unknown): MarketsForm | null {
  if (!isObj(request) || !texts(request.markets) || !isObj(request.strategy) || !isObj(request.costs)) return null;
  const { strategy, costs } = request;
  const text = (raw: unknown) => (typeof raw === "string" ? raw : "");
  const part = (raw: unknown): Record<string, unknown> => (isObj(raw) ? raw : {});
  const [features, score, long, short, weighting] = [strategy.features, strategy.score, strategy.long, strategy.short, strategy.weighting].map(part);
  const shorts = isObj(strategy.short); const pair = strategy.kind === "pair"; const signal = part(features[text(score.feature)]);
  const trend = part((isObj(long.only_if) ? long : short).only_if);
  const form: MarketsForm = {
    ...emptyMarketsForm(), markets: request.markets, timeframe: text(request.timeframe), kind: pair ? "pair" : "rotation",
    ...(pair ? { pair_length: text(strategy.length), enter_at: text(strategy.enter_at), leave_at: text(strategy.leave_at), give_up_at: text(strategy.give_up_at), max_holding_bars: text(strategy.max_holding_bars) } : {
      score: text(signal.kind), score_length: text(signal.length), prefer: score.prefer === "lowest" ? "lowest" as const : "highest" as const, long_count: text(long.count), long_keep: text(long.keep),
      shorts, short_count: text(short.count), short_keep: text(short.keep), average_length: text(part(features[text(trend.right)]).length),
      weighting: weighting.kind === "inverse_volatility" ? "inverse_volatility" as const : "equal" as const, volatility_length: text(weighting.length),
      every_bars: text(part(strategy.rebalance).every_bars), minimum_markets: text(strategy.minimum_markets),
    }),
    invested_percent: percentOf(text(strategy.invested)), capital: text(request.capital), check_percent: text(request.check_percent),
    ...Object.fromEntries(COSTS.map((key) => [key, text(costs[key])])), ...(pair || shorts ? {} : { short_carry_percent_per_year: "" }),
  };
  // Whatever this form cannot say would be lost without a word, so the rebuilt rules must be the stored ones.
  return sorted(renamed(part(buildMarketsRequest(form).strategy))) === sorted(renamed(strategy)) ? form : null;
}
const sorted = (value: unknown): string => JSON.stringify(value, (_, item) => (isObj(item) ? Object.fromEntries(Object.entries(item).sort(([a], [b]) => (a < b ? -1 : 1))) : item));
/** Without the name and the note, which change nothing. */
const renamed = (strategy: Record<string, unknown>) => ({ ...strategy, name: "", note: "" });

export type MarketsTest = {
  version: string; authority: string; strategy_hash: string; kind: "rotation" | "pair"; words: { long?: string; short?: string };
  markets: { name: string; series: string; label: string; candles: number; from: string; to: string; gaps: number; tier_ceiling: string; net: string; trades: number; notes: string[] }[];
  data: Pick<StrategyTest["data"], "candles" | "warm_up" | "build_from" | "build_to" | "check_from" | "check_to" | "timeframe" | "candles_sha256">;
  build: Measures; build_simple: Measures; check: Measures | null; check_simple: Measures | null; highest_exposure: string;
  luck: { runs: number; as_good: number; chance: string; sharpe: string | null; typical_sharpe: string | null; typical_net_return: string } | null;
  other_days: { offset_bars: number; net_return: string; own: boolean }[];
  curve: StrategyTest["curve"];
  trades: { market: string; direction: "LONG" | "SHORT"; opened_at: string; closed_at: string; net: string; candles: number; exit_reason: string }[];
  notes: string[]; limitations: string[];
};

/** Refuses an answer that is not research only, is about other markets, whose parts do not belong together, or that lacks its limits. */
export function validateMarketsTest(body: unknown, asked: readonly string[]): { ok: true; value: MarketsTest } | { ok: false; reason: string } {
  const no = (reason: string) => ({ ok: false as const, reason });
  if (!isObj(body) || !isObj(body.data) || !isObj(body.words) || (body.kind !== "rotation" && body.kind !== "pair")) return no("TEST_BODY_INVALID");
  if (body.authority !== "RESEARCH_ONLY") return no("TEST_CLAIMS_AUTHORITY");
  if (!/^[0-9a-f]{64}$/.test(String(body.data.candles_sha256))) return no("TEST_CANDLES_UNKNOWN");
  if (!measures(body.build) || !measures(body.build_simple) || body.build.bars !== body.build_simple.bars || !dec(body.highest_exposure)) return no("TEST_RESULT_INVALID");
  if (body.check === null ? body.check_simple !== null : !measures(body.check) || !measures(body.check_simple) || body.check.bars !== body.check_simple.bars) return no("TEST_CHECK_INVALID");
  const markets = Array.isArray(body.markets) ? body.markets : [];
  if (!markets.every((item) => isObj(item) && typeof item.name === "string" && dec(item.net) && typeof item.trades === "number" && texts(item.notes))) return no("TEST_MARKETS_INVALID");
  if (JSON.stringify(markets.map((item) => item.series).sort()) !== JSON.stringify([...asked].sort())) return no("TEST_OF_OTHER_MARKETS");
  if (markets.reduce((sum: number, item) => sum + item.trades, 0) !== body.build.trades) return no("TEST_TRADES_DO_NOT_ADD_UP");
  const { luck, other_days: days } = body;
  if (luck !== null && (!isObj(luck) || !Number.isInteger(luck.runs) || !Number.isInteger(luck.as_good) || Number(luck.as_good) > Number(luck.runs)
    || !["chance", "typical_net_return"].every((key) => dec(luck[key])) || !["sharpe", "typical_sharpe"].every((key) => luck[key] === null || dec(luck[key])))) return no("TEST_LUCK_INVALID");
  if (!Array.isArray(days) || !days.every((item) => isObj(item) && Number.isInteger(item.offset_bars) && dec(item.net_return))) return no("TEST_DAYS_INVALID");
  if (!Array.isArray(body.curve) || !body.curve.length || !body.curve.every((p) => isObj(p) && typeof p.at === "string" && dec(p.strategy) && dec(p.hold))) return no("TEST_CURVE_INVALID");
  if (!Array.isArray(body.trades) || !body.trades.every((t) => isObj(t) && typeof t.market === "string" && dec(t.net))) return no("TEST_TRADE_INVALID");
  if (!texts(body.notes) || !texts(body.limitations) || !body.limitations.length) return no("TEST_LIMITATIONS_MISSING");
  return { ok: true, value: body as unknown as MarketsTest };
}

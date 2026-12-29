import { isObj } from "./rebalance";

/** Large research campaigns on invented test markets. The server counts and calculates; here a form is turned into the campaign
 * declaration that the command line reads too, and the answers are checked and shown. */

export type Part = { key: string; reason: string; parameters: { name: string; type: "integer" | "decimal"; values: string[] }[] };
export type DatasetChoice = { timeframe: string; bars: number; start: string; stop: string };
export type CampaignOptions = {
  data: "SYNTHETIC"; processors: number; measures: { memory: boolean; processor_time_of_workers: boolean };
  markets: { market: string; seed: number; persistence: string }[]; datasets: DatasetChoice[];
  signals: Part[]; conditions: Part[]; exits: Part[]; directions: string[]; sorts: string[]; rejections: string[];
};

export type CampaignState = "QUEUED" | "STARTING" | "RUNNING" | "PAUSED" | "CANCELLED" | "FAILED" | "COMPLETED" | "INTERRUPTED";
export type Counts = {
  strategy_hypotheses: number; duplicate_strategies: number; settings: number; markets: number; timeframes: number; datasets: number;
  evaluations: number; bars: number; families?: string[]; market_names?: string[]; timeframe_names?: string[]; exact_checks?: number;
};
export type Campaign = {
  campaign_hash: string; name: string; state: CampaignState; reason: string | null; requested: string | null; problem: string | null;
  evaluations: number; completed: number; remaining: number; passed_screen: number; active_seconds: number;
  evaluations_per_second: number | null; seconds_remaining: number | null; cpu_seconds: number; peak_memory_mb: number;
  storage_mb: number; workers: number | null; created_at: string; counts: Counts;
};
export type Verification = {
  setting_id: string; market: string; timeframe: string; agrees: boolean; same_decisions: boolean; largest_gap: number; ambiguous_bars: number;
  fast: Figures; exact: Figures;
};
type Figures = { net_return: number | null; max_drawdown: number | null; sharpe: number | null; trades: number };
export type CampaignDetail = Campaign & {
  declaration: Record<string, unknown>; verifications: Verification[];
  report: { rejections: Record<string, number>; exact_checks: { checked: number; agree: number; largest_gap: number }; counts: Record<string, number> } | null;
};

export type Setting = {
  setting_id: string; strategy_hash: string; strategy: string; family: string; market: string; timeframe: string; index: number;
  parameters: Record<string, string | number>; net_return: number | null; max_drawdown: number | null; sharpe: number | null;
  trades: number; wins: number; trading_cost: number | null; carry: number | null; outcome: "PASSED_SCREEN" | "REJECTED"; rejections: string[];
};
export type Page = { matched: number; offset: number; sort: string; rows: Setting[] };
export type Group = {
  group: string; evaluations: number; passed_screen: number; median_net_return: number; best_net_return: number;
  median_max_drawdown: number; median_sharpe: number | null; positive_share: number;
};
export type Trade = {
  direction: string; opened_at: string; closed_at: string; entry_price: string; exit_price: string; net: string; trading_cost: string;
  carry: string; bars_held: string; exit_reason: string;
};
export type Check = {
  setting: Setting; exact: Verification; neighbourhood: { neighbours: number; evaluated: number; positive: number; median_net_return: number | null };
  costs: Record<string, string>; curve: { at: string; equity: number; drawdown: number }[]; bars: number; trade_count: number; trades: Trade[];
};
export type Preview = {
  campaign_hash: string; counts: Counts; parts: number; exact_checks: number; state: CampaignState | null;
  estimate: { seconds: number; evaluations: number; workers: number; name: string } | null;
};

export const SIGNAL_NAMES: Record<string, [string, string]> = {
  trend: ["Trend following", "Holds the side on which a fast average is over a slow one."],
  momentum: ["Momentum", "Holds the side the price has moved to over a number of candles."],
  breakout: ["Breakout", "Enters on a new high or low and leaves at the opposite side of a shorter span."],
  reversion: ["Return to the average", "Bets that a price stretched far from its average comes back."],
  pullback: ["Dip in an uptrend", "Buys a short setback while the price is above its long average."],
  weekday: ["Day of the week", "Holds a position on one fixed day of the week."],
};
export const CONDITION_NAMES: Record<string, string> = {
  always: "No filter", with_the_trend: "Only with the long trend", calm: "Only in a calm market", restless: "Only in a restless market",
  straight: "Only after a straight move", heavy_volume: "Only on heavy volume",
};
export const EXIT_NAMES: Record<string, string> = {
  signal: "When the signal ends", stop: "With a stop loss", trailing: "With a trailing stop", time: "After a fixed time",
};
export const DIRECTION_NAMES: Record<string, string> = { long: "Buy only", short: "Sell short only", both: "Both sides" };
export const PARAMETER_NAMES: Record<string, string> = {
  fast_length: "Fast average, candles", slow_length: "Slow average, candles", move_length: "Momentum span, candles",
  move_least: "Smallest move, percent", break_length: "Breakout span, candles", back_length: "Way out span, candles",
  stretch_length: "Average span, candles", stretch_least: "Smallest stretch", stretch_exit: "Way out stretch",
  trend_length: "Long trend, candles", strength_length: "Strength span, candles", strength_low: "Buy below strength",
  strength_high: "Leave above strength", which_day: "Day, 0 is Monday", regime_length: "Long trend filter, candles",
  noise_length: "Noise span, candles", noise_most: "Noise at most", noise_least: "Noise at least", line_length: "Straightness span, candles",
  line_least: "Straightness at least, percent", flow_length: "Volume span, candles", flow_least: "Volume at least, times usual",
  stop: "Stop loss, percent", trail: "Trailing stop, percent", hold: "Longest holding, candles",
};
export const SORT_NAMES: Record<string, string> = {
  return_over_drawdown: "Return for each percent of deepest fall", sharpe: "Steadiness (Sharpe ratio)", max_drawdown: "Smallest deepest fall",
  net_return: "Past return", trades: "Number of trades", win_rate: "Share of winning trades",
};
export const REJECTION_NAMES: Record<string, string> = {
  too_few_trades: "Too few trades", ruined: "Lost the whole account", liquidated: "Was liquidated", no_gain_after_costs: "No gain after costs",
  below_buy_and_hold: "Less than buying and holding",
};
export const STATE_NAMES: Record<CampaignState, string> = {
  QUEUED: "Waiting to start", STARTING: "Starting", RUNNING: "Running", PAUSED: "Paused", CANCELLED: "Cancelled", FAILED: "Failed",
  COMPLETED: "Completed", INTERRUPTED: "Interrupted",
};
const PROBLEMS: Record<string, string> = {
  campaigns_not_connected: "This server has no campaign folder. Start your own terminal to run campaigns.",
  analytics_missing: "The calculation packages for campaigns are not installed here.",
  storage_unavailable: "The campaign files could not be read or written.",
  another_campaign_is_running: "Another campaign is running. Pause or cancel it first.",
  another_check_is_running: "Another exact test is running. Try again when it ends.",
  campaign_is_starting: "The campaign is still starting. Try again in a moment.",
  campaign_is_not_running: "The campaign is not running.",
  campaign_is_cancelled: "A cancelled campaign cannot be continued.",
  campaign_is_completed: "The campaign is already complete.",
  campaign_is_not_complete: "The campaign is not complete yet.",
  campaign_unknown: "This campaign does not exist here.",
  no_such_setting: "This result is not there.",
  source_not_supported_in_this_version: "Only invented test markets can be used.",
  window_reaches_into_the_untouched_holdout: "The period reaches into reserved time that no research may read.",
  window_without_warm_up: "There are too few candles before the period for these rules.",
  more_settings_than_the_budget: "There are more parameter configurations than your limit allows. Raise the limit or choose less.",
  more_evaluations_than_the_budget: "There are more evaluations than your limit allows. Raise the limit or choose less.",
  costs_refused: "Enter every cost as a number of percent.",
  holding_income_is_not_evidence: "A holding cost cannot be negative.",
  strategy_without_admissible_setting: "Some of the chosen values leave a strategy with no allowed combination.",
  range_needs_whole_numbers: "This setting takes whole numbers only.",
  range_unreadable: "Write the values as numbers with commas, or as from:to:step.",
  range_repeats_a_value: "A value is written twice.",
  range_out_of_bounds: "The range is too large or runs backwards.",
  library_parts_make_no_strategy: "These choices make no strategy. Add a direction or another signal.",
  strategy_space_too_large: "One strategy has too many combinations. Narrow its values.",
};
export function problemText(code: string): string {
  if (code.startsWith("range_unused:")) return "A value list is given for a setting that no chosen strategy has.";
  if (code.startsWith("strategy_refused:")) return "One of the values is not allowed for its strategy.";
  return PROBLEMS[code] ?? (code ? "The request was refused." : "The server could not be reached.");
}

/** A share such as 0.25 as the text the number formats read; they do not read exponents. */
export const share = (value: number | null | undefined): string | null =>
  typeof value === "number" && Number.isFinite(value) ? value.toFixed(10) : null;

export function duration(seconds: number | null): string {
  if (seconds === null || !Number.isFinite(seconds)) return "Not measured yet";
  if (seconds < 1.5) return "1 second";
  if (seconds < 90) return `${Math.round(seconds)} seconds`;
  if (seconds < 5400) return `${Math.round(seconds / 60)} minutes`;
  return `${(seconds / 3600).toFixed(1)} hours`;
}

export type CampaignForm = {
  name: string; markets: string[]; timeframe: string; bars: number; signals: string[]; conditions: string[]; exits: string[]; directions: string[];
  ranges: Record<string, string>; fee: string; spread: string; slippage: string; carryLong: string; carryShort: string;
  minimumTrades: string; sample: string; seed: string; exactChecks: string; workers: string; maxSettings: string; maxEvaluations: string;
  memory: string; storage: string; minutes: string;
};

/** Nothing that carries an economic meaning is filled in: costs and the smallest number of trades are the person's. */
export const emptyForm = (options: CampaignOptions): CampaignForm => ({
  name: "Test campaign", markets: options.markets.slice(0, 2).map((item) => item.market), timeframe: "1d", bars: options.datasets[0]?.bars ?? 2000,
  signals: ["trend"], conditions: ["always"], exits: ["signal", "stop"], directions: ["long", "both"], ranges: {},
  fee: "", spread: "", slippage: "", carryLong: "", carryShort: "", minimumTrades: "", sample: "", seed: "7", exactChecks: "6",
  workers: String(Math.max(1, options.processors - 1)), maxSettings: "2000000", maxEvaluations: "20000000", memory: "4096", storage: "2048", minutes: "",
});

const whole = (text: string): number | string => (/^\d+$/.test(text.trim()) ? Number(text.trim()) : text.trim());

function values(text: string): string[] | { from: string; to: string; step: string } {
  const range = text.split(":").map((item) => item.trim());
  if (range.length === 3) return { from: range[0], to: range[1], step: range[2] };
  return text.split(",").map((item) => item.trim()).filter(Boolean);
}

/** The parameters of the chosen parts, each once. */
export function parameters(options: CampaignOptions, form: CampaignForm): Part["parameters"] {
  const chosen = [
    ...options.signals.filter((part) => form.signals.includes(part.key)), ...options.conditions.filter((part) => form.conditions.includes(part.key)),
    ...options.exits.filter((part) => form.exits.includes(part.key)),
  ];
  const found = new Map<string, Part["parameters"][number]>();
  for (const part of chosen) for (const item of part.parameters) if (!found.has(item.name)) found.set(item.name, item);
  return [...found.values()];
}

/** The campaign declaration. The server checks it; what cannot be read is refused there with its reason. */
export function declaration(options: CampaignOptions, form: CampaignForm): Record<string, unknown> {
  const data = options.datasets.find((item) => item.timeframe === form.timeframe && item.bars === form.bars) ?? options.datasets[0];
  const known = new Set(parameters(options, form).map((item) => item.name));
  const ranges = Object.fromEntries(Object.entries(form.ranges).filter(([name, text]) => known.has(name) && text.trim()).map(([name, text]) => [name, values(text)]));
  return {
    schema: "research-campaign-v1", name: form.name.trim(),
    datasets: options.markets.filter((item) => form.markets.includes(item.market)).map((item) => ({
      market: item.market, timeframe: data.timeframe, source: { kind: "synthetic", seed: item.seed, bars: data.bars, persistence: item.persistence },
      window: { start: data.start, stop: data.stop },
    })),
    strategies: [{ library: { signals: form.signals, conditions: form.conditions, exits: form.exits, directions: form.directions }, ...(Object.keys(ranges).length ? { ranges } : {}) }],
    costs: { fee_percent: form.fee.trim(), half_spread_percent: form.spread.trim(), slippage_percent: form.slippage.trim(),
      long_carry_percent_per_year: form.carryLong.trim(), short_carry_percent_per_year: form.carryShort.trim() },
    minimum_trades: whole(form.minimumTrades), seed: whole(form.seed), sample_per_strategy: form.sample.trim() ? whole(form.sample) : null,
    exact_checks: whole(form.exactChecks),
    budget: { max_settings: whole(form.maxSettings), max_evaluations: whole(form.maxEvaluations), workers: whole(form.workers),
      max_memory_mb: whole(form.memory), max_storage_mb: whole(form.storage),
      max_seconds: form.minutes.trim() && /^\d+$/.test(form.minutes.trim()) ? Number(form.minutes.trim()) * 60 : form.minutes.trim() || null },
  };
}

/** What still has to be chosen or typed before the server is asked. */
export function missing(form: CampaignForm): string[] {
  const found: string[] = [];
  if (!form.name.trim()) found.push("Give the campaign a name.");
  if (!form.markets.length) found.push("Choose at least one market.");
  if (![form.signals, form.conditions, form.exits, form.directions].every((list) => list.length)) found.push("Choose at least one signal, filter, way out and direction.");
  if (![form.fee, form.spread, form.slippage, form.carryLong, form.carryShort].every((text) => text.trim())) found.push("Enter all five costs.");
  if (!form.minimumTrades.trim()) found.push("Enter the smallest number of trades a result needs.");
  return found;
}

export function validateOptions(value: unknown): value is CampaignOptions {
  return isObj(value) && value.data === "SYNTHETIC" && ["markets", "datasets", "signals", "conditions", "exits", "directions", "sorts"].every((key) => Array.isArray(value[key])) && isObj(value.measures);
}

export function validateCampaign(value: unknown): value is Campaign {
  return isObj(value) && typeof value.campaign_hash === "string" && /^[0-9a-f]{64}$/.test(value.campaign_hash) && typeof value.name === "string"
    && String(value.state) in STATE_NAMES && ["evaluations", "completed", "passed_screen"].every((key) => typeof value[key] === "number") && isObj(value.counts);
}

export type Answer<T> = { ok: true; value: T } | { ok: false; code: string };

export async function campaignRequest<T>(query: string, post?: unknown): Promise<Answer<T>> {
  try {
    const response = await fetch(`/api/research-campaigns${query}`, post === undefined ? { cache: "no-store" }
      : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(post) });
    const data = await response.json().catch(() => null) as { detail?: { code?: string } | string } | null;
    if (response.ok && data) return { ok: true, value: data as T };
    return { ok: false, code: data && typeof data.detail === "object" ? data.detail.code ?? "refused" : "refused" };
  } catch { return { ok: false, code: "" }; }
}

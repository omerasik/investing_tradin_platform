import { isObj } from "./rebalance";

/** Large research campaigns, on invented test markets or on the recorded prices of the connected folder. The server counts and calculates; here a form is turned into the campaign
 * declaration that the command line reads too, and the answers are checked and shown. */

export type Part = { key: string; reason: string; parameters: { name: string; type: "integer" | "decimal"; values: string[] }[] };
export type DatasetChoice = { timeframe: string; bars: number; start: string; stop: string };
export type Coverage = {
  connected: boolean; synthetic: boolean; timeframes: string[]; protected_from: string;
  markets: { symbol: string; first: string; last: string; months: number }[];
};
/** How the register of research knows a period of a market: used before, fresh, or unknown. */
export type Standing = { market: string; start: string; stop: string; standing: string; experiments: number };
export type Luck = { draws: number; level: string; tested: number; beyond_luck: number; smallest_chance: number | null; calibrated: boolean };
export type CampaignOptions = {
  data: "SYNTHETIC"; recorded: Coverage; processors: number; measures: { memory: boolean; processor_time_of_workers: boolean };
  markets: { market: string; seed: number; persistence: string }[]; datasets: DatasetChoice[];
  signals: Part[]; conditions: Part[]; exits: Part[]; directions: string[]; sorts: string[]; rejections: string[];
};

export type CampaignState = "QUEUED" | "STARTING" | "RUNNING" | "PAUSED" | "CANCELLED" | "FAILED" | "COMPLETED" | "INTERRUPTED";
export type Counts = {
  strategy_hypotheses: number; duplicate_strategies: number; settings: number; markets: number; timeframes: number; datasets: number;
  evaluations: number; bars: number; economic_hypotheses?: number; data?: string; families?: string[]; market_names?: string[]; timeframe_names?: string[]; exact_checks?: number;
};
export type Campaign = {
  campaign_hash: string; name: string; state: CampaignState; reason: string | null; requested: string | null; problem: string | null;
  evaluations: number; completed: number; remaining: number; passed_screen: number; active_seconds: number;
  evaluations_per_second: number | null; seconds_remaining: number | null; cpu_seconds: number; peak_memory_mb: number;
  storage_mb: number; workers: number | null; created_at: string; counts: Counts; register?: Standing[];
};
export type Verification = {
  setting_id: string; market: string; timeframe: string; agrees: boolean; same_decisions: boolean; largest_gap: number; ambiguous_bars: number;
  nearly_lost?: boolean; fast: Figures; exact: Figures;
};
type Figures = { net_return: number | null; max_drawdown: number | null; sharpe: number | null; trades: number };
export type CampaignDetail = Campaign & {
  declaration: Record<string, unknown>; verifications: Verification[];
  report: {
    rejections: Record<string, number>; exact_checks: { checked: number; agree: number; largest_gap: number }; counts: Record<string, number>;
    data?: string | null; luck?: Luck | null;
  } | null;
};

export type Setting = {
  setting_id: string; strategy_hash: string; strategy: string; family: string; market: string; timeframe: string; index: number;
  parameters: Record<string, string | number>; net_return: number | null; max_drawdown: number | null; sharpe: number | null;
  trades: number; wins: number; trading_cost: number | null; carry: number | null; outcome: "PASSED_SCREEN" | "REJECTED"; rejections: string[];
  luck?: "NOT_TESTED" | "BEYOND_LUCK" | "NOT_BEYOND_LUCK"; luck_chance?: number | null;
};
export type Page = { matched: number; offset: number; sort: string; rows: Setting[] };
export type Group = {
  group: string; evaluations: number; passed_screen: number; median_net_return: number; best_net_return: number;
  median_max_drawdown: number; median_sharpe: number | null; positive_share: number;
};
export type Trade = {
  direction: string; opened_at: string; closed_at: string; entry_price: string; exit_price: string; net: string; trading_cost: string;
  carry: string; bars_held: string; exit_reason: string; funding?: string;
};
export type Breakdown = { trading_cost: number | null; funding: number | null; net_return_at_double_costs: number | null; holding_net_return: number | null };
export type Check = {
  setting: Setting; exact: Verification; neighbourhood: { neighbours: number; evaluated: number; positive: number; median_net_return: number | null };
  data?: string; breakdown?: Breakdown; costs: Record<string, string>; curve: { at: string; equity: number; drawdown: number }[]; bars: number; trade_count: number; trades: Trade[];
};
export type Preview = {
  campaign_hash: string; data?: string; register?: Standing[]; counts: Counts; parts: number; exact_checks: number; state: CampaignState | null;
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
  net_return: "Past return", trades: "Number of trades", win_rate: "Share of winning trades", luck: "Smallest chance of being luck",
};
export const LUCK_NAMES: Record<string, string> = { NOT_TESTED: "Not tested", BEYOND_LUCK: "Beyond luck", NOT_BEYOND_LUCK: "Not beyond luck" };
export const STANDING_NAMES: Record<string, string> = {
  UNUSED: "Not used by earlier research", USED: "Used by earlier research", SEARCHED: "Searched by earlier research",
  UNKNOWN: "Earlier use is not known", RESERVED: "Reserved time",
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
  source_not_supported_in_this_version: "This kind of price source cannot be used.",
  window_reaches_a_protected_period: "The period reaches into protected time that no research may read. Choose an earlier last day.",
  window_outside_the_history: "The period is outside the stored history. Check the first and the last day.",
  history_not_connected: "No folder of recorded prices is connected to this server.",
  window_not_covered: "The stored prices do not reach the first or the last day of the period. Choose a period inside the stored history.",
  month_not_stored: "A month of the period is not stored. Download it or choose another period.",
  market_not_available: "Recorded prices of this market cannot be used.",
  timeframe_unknown: "This candle length cannot be used.",
  files_changed_since_the_declaration: "The stored price files changed since this campaign was set up. Set up a new campaign.",
  files_refused: "The stored price files could not be read.",
  too_many_candles: "The period holds too many candles for one campaign. Choose a shorter period or longer candles.",
  real_and_synthetic_data_mixed: "Recorded and invented prices cannot be mixed in one campaign.",
  recorded_prices_are_exploratory_only: "Recorded prices can only be used for exploration. Confirm it before you continue.",
  funding_is_charged_so_holding_costs_must_be_zero: "Funding is charged from the recorded payments, so holding costs must be zero.",
  strategy_needs_funding: "One of the chosen filters needs funding payments, which only recorded prices have.",
  luck_test_incomplete: "Enter both numbers of the luck test.",
  luck_draws_out_of_range: "The number of luck draws must be from 99 to 9999.",
  luck_level_out_of_range: "The luck level must be above 0 and at most 50 percent, and large enough for the number of draws.",
  luck_test_needs_one_common_window: "The luck test needs the same period for every market.",
  window_too_short_for_the_luck_test: "The period is too short for the luck test. Choose a longer period or shorter candles.",
  maintenance_invalid: "Enter the maintenance margin as a percent below 100 together with where you read it, or leave both empty.",
  dataset_declared_twice: "The same data is chosen twice.",
  campaign_too_large_to_read: "The campaign is too large to read here.",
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
  source: "synthetic" | "recorded"; symbols: string[]; timeframes: string[]; firstDay: string; lastDay: string; exploratory: boolean;
  draws: string; level: string; maintenance: string; maintenanceSource: string;
  name: string; markets: string[]; timeframe: string; bars: number; signals: string[]; conditions: string[]; exits: string[]; directions: string[];
  ranges: Record<string, string>; fee: string; spread: string; slippage: string; carryLong: string; carryShort: string;
  minimumTrades: string; sample: string; seed: string; exactChecks: string; workers: string; maxSettings: string; maxEvaluations: string;
  memory: string; storage: string; minutes: string;
};

/** Nothing that carries an economic meaning is filled in: costs and the smallest number of trades are the person's. */
export const emptyForm = (options: CampaignOptions): CampaignForm => ({
  source: "synthetic", symbols: (options.recorded?.markets ?? []).slice(0, 2).map((item) => item.symbol), timeframes: ["4h"], firstDay: "", lastDay: "",
  exploratory: false, draws: "", level: "", maintenance: "", maintenanceSource: "",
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

/** A typed percent as the fraction the server reads, by moving the point in the text: no binary rounding. What is not a
 * plain number is returned as typed, so that the server refuses it. */
export function percentFraction(text: string): string {
  const found = /^(\d*)(?:\.(\d*))?$/.exec(text.trim());
  if (!found || !`${found[1]}${found[2] ?? ""}`) return text.trim();
  const whole = found[1].padStart(3, "0");
  const digits = `${whole.slice(0, -2)}.${whole.slice(-2)}${found[2] ?? ""}`;
  const plain = digits.replace(/0+$/, "").replace(/\.$/, "").replace(/^0+(?=\d)/, "");
  return plain || "0";
}

const dayAfter = (day: string): string => {
  const at = new Date(`${day}T00:00:00Z`);
  if (Number.isNaN(at.getTime())) return day;
  at.setUTCDate(at.getUTCDate() + 1);
  return at.toISOString().slice(0, 10);
};
const instant = (day: string) => `${day}T00:00:00+00:00`;
const monthStart = (month: string, later: number): string => {
  const [year, number] = month.split("-").map(Number);
  return new Date(Date.UTC(year, number - 1 + later, 1)).toISOString().slice(0, 10);
};

/** The longest period that every chosen market has, leaving two months before it for the candles the rules need, and ending
 * before the protected time. ``null`` when there is none. */
export function commonPeriod(recorded: Coverage, symbols: string[]): { firstDay: string; lastDay: string } | null {
  const chosen = recorded.markets.filter((item) => symbols.includes(item.symbol));
  if (!chosen.length) return null;
  const first = chosen.map((item) => monthStart(item.first, 2)).sort().at(-1)!;
  const ends = [...chosen.map((item) => monthStart(item.last, 1)), recorded.protected_from.slice(0, 10)].sort()[0];
  const last = new Date(`${ends}T00:00:00Z`);
  last.setUTCDate(last.getUTCDate() - 1);
  const lastDay = last.toISOString().slice(0, 10);
  return first <= lastDay ? { firstDay: first, lastDay } : null;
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
  const recorded = form.source === "recorded";
  const window = { start: instant(form.firstDay), stop: instant(dayAfter(form.lastDay)) };
  const datasets = recorded
    ? options.recorded.markets.filter((item) => form.symbols.includes(item.symbol)).flatMap((item) => options.recorded.timeframes
      .filter((timeframe) => form.timeframes.includes(timeframe)).map((timeframe) => ({ market: item.symbol, timeframe, source: { kind: "binance-vision-um" }, window })))
    : options.markets.filter((item) => form.markets.includes(item.market)).map((item) => ({
      market: item.market, timeframe: data.timeframe, source: { kind: "synthetic", seed: item.seed, bars: data.bars, persistence: item.persistence },
      window: { start: data.start, stop: data.stop },
    }));
  return {
    schema: "research-campaign-v1", name: form.name.trim(), datasets,
    ...(recorded ? {
      research_use: form.exploratory ? "EXPLORATORY" : "",
      luck: { draws: whole(form.draws), level: percentFraction(form.level) },
      maintenance: form.maintenance.trim() || form.maintenanceSource.trim()
        ? { rate: percentFraction(form.maintenance), source: form.maintenanceSource.trim() } : null,
    } : {}),
    strategies: [{ library: { signals: form.signals, conditions: form.conditions, exits: form.exits, directions: form.directions }, ...(Object.keys(ranges).length ? { ranges } : {}) }],
    costs: { fee_percent: form.fee.trim(), half_spread_percent: form.spread.trim(), slippage_percent: form.slippage.trim(),
      long_carry_percent_per_year: recorded ? "0" : form.carryLong.trim(), short_carry_percent_per_year: recorded ? "0" : form.carryShort.trim() },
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
  const recorded = form.source === "recorded";
  if (!(recorded ? form.symbols : form.markets).length) found.push("Choose at least one market.");
  if (recorded) {
    if (!form.timeframes.length) found.push("Choose at least one candle length.");
    if (!form.firstDay || !form.lastDay) found.push("Enter the first and the last day of the period.");
    if (!form.draws.trim() || !form.level.trim()) found.push("Enter both numbers of the luck test.");
    if (!form.exploratory) found.push("Confirm that the result is only exploratory.");
  }
  if (![form.signals, form.conditions, form.exits, form.directions].every((list) => list.length)) found.push("Choose at least one signal, filter, way out and direction.");
  if (recorded) {
    if (![form.fee, form.spread, form.slippage].every((text) => text.trim())) found.push("Enter all three trading costs.");
  } else if (![form.fee, form.spread, form.slippage, form.carryLong, form.carryShort].every((text) => text.trim())) found.push("Enter all five costs.");
  if (!form.minimumTrades.trim()) found.push("Enter the smallest number of trades a result needs.");
  return found;
}

export function validateOptions(value: unknown): value is CampaignOptions {
  return isObj(value) && value.data === "SYNTHETIC" && isObj(value.recorded) && Array.isArray(value.recorded.markets) && ["markets", "datasets", "signals", "conditions", "exits", "directions", "sorts"].every((key) => Array.isArray(value[key])) && isObj(value.measures);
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

import { isObj } from "./rebalance";
import { ruleWords } from "./strategy-builder";
import { count, type Checked } from "./trade-journal";

/** Reports of automated strategy searches. The server checked that a file is whole; nobody checked that its numbers are true. */
export const SEARCHES_VERSION = "strategy-searches-v1";
export const REJECTED_PAGE_SIZE = 50;
export const MAX_REPORT_CHARS = 2_000_000;

type Window = { from: string; to: string; bars: number; holes: number; use_of_this_window: number; level: number };
type Passive = { net_return: number | null; max_drawdown: number | null; sharpe: number | null };
export type SearchRow = {
  campaign_hash: string; content_hash: string; market: string; data: "SYNTHETIC" | "RECORDED"; candidates: number; hypotheses: number;
  search: Window & { variants_tried: number; variants_judged: number; campaigns_on_this_market: number; smallest_p: number };
  validation: { opened: false } | (Window & { opened: true; finalists: number; buy_and_hold: Passive });
  added_at: string; same_prices: number; uncounted: number;
};
export type SearchResult = {
  hypothesis: string; reason_to_expect_it: string; strategy_hash: string; variants_tried: number; variants_judged: number; reasons: string[]; next: string[];
  verdict: "CANDIDATE" | "REJECTED"; net_return?: number | null; above_the_market?: number | null; max_drawdown?: number | null; trades?: number | null; p_search?: number | null;
  overfit_probability?: number | null; at_the_edge?: string[] | null; parameters?: Record<string, string> | null;
  validation?: (Passive & { trades: number; win_rate: number | null; p_value: number; above_the_market: number | null; years: [number, number | null][] }) | null;
  rules: { words: Record<string, string>; exits: Record<string, string> } | null;
};
export type RelatedSearch = Pick<SearchRow, "campaign_hash" | "market" | "search" | "validation" | "candidates" | "added_at"> & { uncounted: boolean };
export type SearchDetail = {
  search: SearchRow; costs: Record<string, string>; gates: Record<string, string | number>; settings: Record<string, unknown>; incomplete_bars: number; related: RelatedSearch[];
  reasons: Record<string, number>; candidates: SearchResult[]; rejected: { total: number; offset: number; limit: number; reason: string | null; results: SearchResult[] };
};

const HASH = /^[0-9a-f]{64}$/;
export const isSearchId = (text: string): boolean => HASH.test(text);
export const isReason = (text: string): boolean => /^[A-Z][A-Z_]{2,60}$/.test(text);
export const searchHref = (id: string, reason?: string | null, from = 0): string => {
  const query = new URLSearchParams({ ...(reason ? { reason } : {}), ...(from > 0 ? { from: String(from) } : {}) }).toString();
  return `/strategy-lab/searches/${id}${query ? `?${query}` : ""}`;
};

const number = (value: unknown) => typeof value === "number" && Number.isFinite(value);
const optional = (value: unknown) => value === undefined || value === null || number(value);
const windowOk = (value: unknown): boolean => isObj(value) && typeof value.from === "string" && typeof value.to === "string" && number(value.level)
  && [value.bars, value.holes, value.use_of_this_window].every(count) && Number(value.use_of_this_window) >= 1;

function badHead(row: unknown): string | null {
  if (!isObj(row) || !isSearchId(String(row.campaign_hash)) || typeof row.market !== "string" || typeof row.added_at !== "string") return "SEARCH_IDENTITY_INVALID";
  if (!windowOk(row.search) || !isObj(row.search) || ![row.candidates, row.search.variants_tried, row.search.variants_judged].every(count)) return "SEARCH_BODY_INVALID";
  if (!isObj(row.validation) || typeof row.validation.opened !== "boolean") return "SEARCH_CHECK_INVALID";
  if (row.validation.opened ? !windowOk(row.validation) || !isObj(row.validation.buy_and_hold) : row.candidates !== 0) return "SEARCH_CHECK_INVALID";
  return null;
}
function badRow(row: unknown): string | null {
  const problem = badHead(row);
  if (problem || !isObj(row)) return problem ?? "SEARCH_IDENTITY_INVALID";
  return ["SYNTHETIC", "RECORDED"].includes(String(row.data)) && [row.hypotheses, row.same_prices, row.uncounted].every(count) ? null : "SEARCH_BODY_INVALID";
}
function badResult(row: unknown, verdict: SearchResult["verdict"]): string | null {
  if (!isObj(row) || typeof row.hypothesis !== "string" || typeof row.reason_to_expect_it !== "string" || ![row.variants_tried, row.variants_judged].every(count)) return "RESULT_INVALID";
  const { reasons, next, validation, rules } = row;
  if (row.verdict !== verdict || !Array.isArray(reasons) || !Array.isArray(next) || (reasons.length === 0) !== (verdict === "CANDIDATE")) return "RESULT_VERDICT_INVALID";
  if (![row.net_return, row.above_the_market, row.max_drawdown, row.trades, row.p_search, row.overfit_probability].every(optional)) return "RESULT_FIGURE_INVALID";
  if (validation ? !isObj(validation) || !number(validation.p_value) || !count(validation.trades) || ![validation.net_return, validation.max_drawdown, validation.win_rate].every(optional) : verdict === "CANDIDATE") return "RESULT_CHECK_INVALID";
  return rules === null || (isObj(rules) && isObj(rules.words) && isObj(rules.exits)) ? null : "RESULT_RULES_INVALID";
}
const labelled = (body: unknown): body is Record<string, unknown> => isObj(body) && body.version === SEARCHES_VERSION && body.authority === "RESEARCH_ONLY" && body.evidence_classification === "USER_PROVIDED_UNVERIFIED";

export function validateSearches(body: unknown): Checked<SearchRow[]> {
  if (!labelled(body) || !Array.isArray(body.searches)) return { ok: false, reason: "SEARCHES_LABEL_INVALID" };
  const problem = body.searches.map(badRow).find(Boolean);
  return problem ? { ok: false, reason: problem } : { ok: true, value: body.searches as SearchRow[] };
}

export function validateSearch(body: unknown): Checked<SearchDetail> {
  if (!labelled(body) || !isObj(body.rejected) || !Array.isArray(body.rejected.results) || !Array.isArray(body.candidates) || !Array.isArray(body.related)) return { ok: false, reason: "SEARCH_LABEL_INVALID" };
  if (!isObj(body.costs) || !isObj(body.gates) || !isObj(body.settings) || !isObj(body.reasons) || !Object.values(body.reasons).every(count) || ![body.rejected.total, body.rejected.offset, body.rejected.limit].every(count)) return { ok: false, reason: "SEARCH_BODY_INVALID" };
  const problem = badRow(body.search) ?? body.related.map(badHead).find(Boolean) ?? body.candidates.map((row) => badResult(row, "CANDIDATE")).find(Boolean)
    ?? (body.rejected.results as unknown[]).map((row) => badResult(row, "REJECTED")).find(Boolean);
  if (problem) return { ok: false, reason: problem };
  return body.candidates.length === (body.search as SearchRow).candidates ? { ok: true, value: body as unknown as SearchDetail } : { ok: false, reason: "SEARCH_CANDIDATES_MISSING" };
}

const SIGNAL: Record<string, string> = {
  trend: "Follow the trend", momentum: "Buy what rose", breakout: "Buy a new high", reversion: "Back to the average", pullback: "Buy a dip in a trend", weekday: "A fixed day of the week",
};
const SHORT_SIGNAL: Record<string, string> = { momentum: "Sell what fell", breakout: "Sell a new low" };
const BOTH_SIGNAL: Record<string, string> = { momentum: "Go with past winners and losers", breakout: "Go with a new high or low" };
const CONDITION: Record<string, string> = {
  always: "", with_the_trend: "only with the long trend", calm: "only in a calm market", restless: "only in a restless market", straight: "only after a straight move", heavy_volume: "only on heavy volume",
};
const EXIT: Record<string, string> = { signal: "", stop: "stop loss", trailing: "trailing stop", time: "time limit" };
const DIRECTION: Record<string, string> = { long: "Bets on rising prices", short: "Bets on falling prices", both: "Bets in both directions" };

/** The key of a hypothesis in words. An unknown key stays as it is. */
export function ideaWords(key: string): { title: string; direction: string } {
  const [signal, condition, exit, direction] = key.split(".");
  if (!(signal in SIGNAL) || !(condition in CONDITION) || !(exit in EXIT) || !(direction in DIRECTION)) return { title: key, direction: "" };
  const name = (direction === "short" ? SHORT_SIGNAL[signal] : direction === "both" ? BOTH_SIGNAL[signal] : null) ?? SIGNAL[signal];
  return { title: [name, CONDITION[condition], EXIT[exit]].filter(Boolean).join(", "), direction: DIRECTION[direction] };
}

export const REASONS: Record<string, string> = {
  TOO_FEW_TRADES: "Too few trades to judge",
  NOT_BETTER_THAN_LUCK: "Not better than luck",
  NO_PROFIT_AFTER_COSTS: "No profit after costs",
  FAILS_WALKING_FORWARD: "Fails when its values are chosen from earlier prices only",
  FAILS_WITH_HIGHER_COSTS: "Fails with higher costs",
  NEIGHBOURS_FAIL: "Fails with slightly different values",
  NEIGHBOURS_NOT_TESTABLE: "No similar values to compare with",
  OVERFITTED: "Fitted to the past",
  OVERFITTING_NOT_TESTABLE: "Fitting to the past could not be tested",
  ENGINES_DISAGREE: "The two calculations disagree",
  VALIDATION_WINDOW_WAS_SEARCHED: "The check prices were searched before",
  VALIDATION_WITHOUT_PROFIT: "No profit in the check part",
  VALIDATION_NOT_BETTER_THAN_LUCK: "Not better than luck in the check part",
};
const QUESTIONS: Record<string, string> = {
  REPEAT_ON_ANOTHER_MARKET: "Does it also work on another market?",
  OBSERVE_ON_NEW_DATA: "Does it hold on prices that are still to come?",
  NEEDS_MORE_DATA_OR_SHORTER_BARS: "Would more history or shorter candles give enough trades?",
  PROFIT_LOST_TO_COSTS_TRY_LONGER_BARS: "It earned before costs. Would longer candles trade less?",
  BEST_VALUE_AT_THE_EDGE_WIDEN_THE_RANGE: "The best value lies at the end of its range. Is there a better one beyond it?",
  EFFECT_FADED_COMPARE_THE_PERIODS: "It worked first and not later. What changed?",
};
const plain = (code: string) => code.charAt(0) + code.slice(1).toLowerCase().replaceAll("_", " ");
export const reasonWords = (code: string): string => REASONS[code] ?? plain(code);
export const questionWords = (code: string): string => QUESTIONS[code] ?? plain(code);

const EXITS: Record<string, [string, string]> = {
  stop_loss_percent: ["Stop loss", "%"], take_profit_percent: ["Profit target", "%"], trailing_stop_percent: ["Trailing stop", "%"], max_holding_bars: ["Longest holding time", " candles"],
};
/** The rules and exits of the shown version as labelled lines. */
export function ruleLines(rules: SearchResult["rules"]): [string, string][] {
  if (!rules) return [];
  const slots = [["Buy when", "long_entry"], ["Sell when", "long_exit"], ["Sell short when", "short_entry"], ["Buy back when", "short_exit"]] as const;
  return [
    ...slots.filter(([, slot]) => rules.words[slot] && rules.words[slot] !== "never").map(([label, slot]): [string, string] => [label, ruleWords(rules.words[slot], {})]),
    ...Object.entries(rules.exits).map(([name, value]): [string, string] => [EXITS[name]?.[0] ?? name, `${value}${EXITS[name]?.[1] ?? ""}`]),
  ];
}

/** A figure of the report as decimal text, so that the shared formatting applies. */
export const figure = (value: number | null | undefined): string | null => (number(value) ? (value as number).toFixed(6) : null);
/** How often luck alone does as well: 0.0444 is "4.4%". Never rounded down to 0. */
export const luck = (p: number | null | undefined): string | null => (!number(p) ? null : (p as number) < 0.001 ? "below 0.1%" : `${((p as number) * 100).toFixed(1)}%`);

const REFUSALS: Record<string, string> = {
  report_is_not_json: "This file is not a search report. Choose the file that the search wrote with --report.",
  report_of_a_trial: "This is the report of a trial of fixed rules (alpha_discovery.py trial). This page only shows searches (alpha_discovery.py run), so its figures are in the file only.",
  not_a_search_report: "This file is not a search report. Choose the file that the search wrote with --report.",
  report_was_altered: "This file was changed after the search wrote it, so it is not stored.",
  report_has_unknown_or_missing_fields: "Parts of this report are missing or unknown. It may come from another version of the search.",
  report_contradicts_itself: "The parts of this report do not fit together, so it is not stored.",
  report_reaches_into_the_untouched_holdout: "This report uses prices that must stay untouched, so it is not stored.",
  report_is_too_large: "This file is too large.",
  another_report_of_this_search_is_stored: "Another report of the same search is stored already. The same search must always give the same report.",
  no_room_for_more_reports: "There is no room for more reports.",
};

/** Sends the file as text, because its hash is that of the text. */
export async function addReport(text: string): Promise<{ ok: true; id: string } | { ok: false; message: string }> {
  if (text.length > MAX_REPORT_CHARS) return { ok: false, message: REFUSALS.report_is_too_large };
  try {
    const response = await fetch("/api/strategy-searches", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ report: text }) });
    const body: unknown = await response.json();
    if (response.ok && isObj(body) && isSearchId(String(body.campaign_hash))) return { ok: true, id: String(body.campaign_hash) };
    const detail = isObj(body) ? body.detail : null;
    if (typeof detail === "string" && REFUSALS[detail]) return { ok: false, message: REFUSALS[detail] };
    return { ok: false, message: response.status === 422 ? REFUSALS.not_a_search_report : "The report could not be stored. Try again in a moment." };
  } catch { return { ok: false, message: "The report could not be sent. Check the connection and try again." }; }
}

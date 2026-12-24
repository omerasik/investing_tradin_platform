import { isObj } from "./rebalance";
import { count, type Checked } from "./trade-journal";

/** The list of the search that goes on by itself. The server calculated every figure; here they are only shown. */
export const SEARCH_VERSION = "auto-search-v1";

export type SearchResult = {
  net_return: string; with_higher_costs: string; max_drawdown: string; trades: number;
  markets: { market: string; net_return: string; trades: number; wins: number }[]; years: { year: number; net_return: string }[];
};
export type SearchEvaluation = { firm: string; program: string; days: number; first_days: number; separate_windows: number; counts: Record<string, number> };
export type Listed = {
  strategy_hash: string; found_in_round: number; chance_of_luck: number; reason_to_expect_it: string; rules: Record<string, string>; exits: Record<string, string>;
  result: SearchResult | null; evaluations: SearchEvaluation[];
};
export type SearchReport = {
  data: "RECORDED" | "SYNTHETIC"; made_at: string; since: string | null; complete: boolean; rounds: number; strategies: number; settings: number; outcomes: Record<string, number>; board: Listed[];
  plan: { window: [string, string]; risk_percent: string; costs: Record<string, string>; markets: [string, string, string | null][] };
};
export type AutoSearch = { connected: boolean; reasons: Record<string, string>; report: SearchReport | null };

const isNumber = (value: unknown): boolean => typeof value === "string" && /^-?\d+(\.\d+)?$/.test(value);
const isText = (value: unknown): value is string => typeof value === "string" && value.length > 0;
const texts = (value: unknown): boolean => isObj(value) && Object.values(value).every(isText);
const counts = (value: unknown): boolean => isObj(value) && Object.values(value).every(count);

function badResult(result: unknown): boolean {
  if (!isObj(result) || ![result.net_return, result.with_higher_costs, result.max_drawdown].every(isNumber) || !count(result.trades)) return true;
  return !Array.isArray(result.markets) || !result.markets.every((row) => isObj(row) && isText(row.market) && isNumber(row.net_return) && count(row.trades) && count(row.wins))
    || !Array.isArray(result.years) || !result.years.every((row) => isObj(row) && count(row.year) && isNumber(row.net_return));
}

function badRow(row: unknown): boolean {
  if (!isObj(row) || !/^[0-9a-f]{64}$/.test(String(row.strategy_hash)) || !count(row.found_in_round) || !isText(row.reason_to_expect_it) || !texts(row.rules) || !texts(row.exits)) return true;
  if (typeof row.chance_of_luck !== "number" || !(row.chance_of_luck > 0 && row.chance_of_luck <= 1)) return true;
  if (!Array.isArray(row.evaluations) || !row.evaluations.every((item) => isObj(item) && isText(item.firm) && isText(item.program) && count(item.days) && count(item.first_days) && count(item.separate_windows) && counts(item.counts))) return true;
  return row.result !== null && badResult(row.result);
}

function badReport(report: unknown): string | null {
  if (!isObj(report) || report.authority !== "RESEARCH_ONLY" || report.promotable !== false || !["RECORDED", "SYNTHETIC"].includes(String(report.data))) return "SEARCH_REPORT_INVALID";
  if (!isText(report.made_at) || typeof report.complete !== "boolean" || ![report.rounds, report.strategies, report.settings].every(count) || !counts(report.outcomes)) return "SEARCH_REPORT_INVALID";
  const { plan } = report;
  if (!isObj(plan) || !Array.isArray(plan.window) || plan.window.length !== 2 || !plan.window.every(isText) || !isNumber(plan.risk_percent) || !isObj(plan.costs) || !Array.isArray(plan.markets)) return "SEARCH_PLAN_INVALID";
  return Array.isArray(report.board) && !report.board.some(badRow) ? null : "SEARCH_LIST_INVALID";
}

export function validateAutoSearch(body: unknown): Checked<AutoSearch> {
  if (!isObj(body) || body.version !== SEARCH_VERSION || body.authority !== "RESEARCH_ONLY" || typeof body.connected !== "boolean" || !texts(body.reasons)) return { ok: false, reason: "SEARCH_LABEL_INVALID" };
  const problem = body.report === null ? null : badReport(body.report);
  return problem ? { ok: false, reason: problem } : { ok: true, value: body as AutoSearch };
}

/** "15 in 100"; what is below one in a hundred gets one more digit. */
export const inHundred = (part: number): string => `${part < 0.01 ? (part * 100).toFixed(1) : Math.round(part * 100)} in 100`;
export const EXIT_WORDS: Record<string, string> = { stop_loss_percent: "Stop", take_profit_percent: "Profit target", trailing_stop_percent: "Trailing stop", max_holding_bars: "Longest time" };
export const exitText = (name: string, value: string): string => `${EXIT_WORDS[name] ?? name}: ${name === "max_holding_bars" ? `${value} hours` : `${value}%`}`;
/** The short name of a listed strategy, the same on every page load. */
export const shortName = (hash: string): string => hash.slice(0, 6).toUpperCase();

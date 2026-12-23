import { dec, isObj, units } from "./rebalance";

/** Challenge odds: the typed rules and results go to the server, which calculates; this file checks the answer. */
export const LOSS_KINDS = [["FIXED", "Start"], ["TRAILING_DAY", "Day end"], ["TRAILING_TRADE", "Peak"]] as const;
export type LossKind = (typeof LOSS_KINDS)[number][0];
export type OddsForm = {
  target_percent: string; total_loss_percent: string; total_loss_kind: LossKind | ""; daily_loss_kind: "NONE" | "PERCENT" | ""; daily_loss_percent: string;
  days: string; trades_per_day: string; win_rate_percent: string; gain_percent: string; loss_percent: string;
};
export const EMPTY_ODDS: OddsForm = {
  target_percent: "", total_loss_percent: "", total_loss_kind: "", daily_loss_kind: "", daily_loss_percent: "", days: "", trades_per_day: "", win_rate_percent: "", gain_percent: "", loss_percent: "",
};
export type Odds = {
  version: string; target_reached_percent: string; total_loss_percent: string; daily_loss_percent: string; open_percent: string;
  half_of_targets_by_day: number | null; days: number; average_trade_percent: string; break_even_win_rate_percent: string;
  win_rates: { win_rate_percent: string; target_percent: string; loss_percent: string; typed: boolean }[]; limitations: string[];
};

const WHOLE = 100n * 10n ** 8n;
const share = (v: unknown): v is string => dec(v) && units(v) >= 0n && units(v) <= WHOLE;

/** Refuses an answer whose four outcomes are not 100% together. */
export function validateOdds(body: unknown): { ok: true; value: Odds } | { ok: false; reason: string } {
  if (!isObj(body) || !Array.isArray(body.win_rates)) return { ok: false, reason: "ODDS_BODY_INVALID" };
  const outcomes = [body.target_reached_percent, body.total_loss_percent, body.daily_loss_percent, body.open_percent];
  if (!outcomes.every(share) || !dec(body.average_trade_percent) || !share(body.break_even_win_rate_percent) || typeof body.days !== "number"
    || !(body.half_of_targets_by_day === null || typeof body.half_of_targets_by_day === "number")) return { ok: false, reason: "ODDS_FIELD_INVALID" };
  if (outcomes.reduce((sum: bigint, value) => sum + units(String(value)), 0n) !== WHOLE) return { ok: false, reason: "ODDS_DO_NOT_ADD_UP" };
  if (!body.win_rates.every((row) => isObj(row) && share(row.win_rate_percent) && share(row.target_percent) && dec(row.loss_percent) && typeof row.typed === "boolean")
    || body.win_rates.filter((row) => row.typed).length !== 1) return { ok: false, reason: "ODDS_ROW_INVALID" };
  if (!Array.isArray(body.limitations) || !body.limitations.length || !body.limitations.every((l) => typeof l === "string")) return { ok: false, reason: "ODDS_LIMITATIONS_MISSING" };
  return { ok: true, value: body as unknown as Odds };
}

/** The typed text as the request body. An empty field is left out, so the server asks for it by name. */
export function buildOddsRequest(form: OddsForm): Record<string, string> {
  return Object.fromEntries(Object.entries(form).map(([key, value]) => [key, value.trim()])
    .filter(([key, value]) => value && (key !== "daily_loss_percent" || form.daily_loss_kind === "PERCENT")));
}

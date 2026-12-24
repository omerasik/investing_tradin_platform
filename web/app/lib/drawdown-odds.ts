import { dec, isObj, units } from "./rebalance";

/** Odds of a fall: the typed trade figures go to the server, which calculates; this file checks the answer. */
export type FallForm = { win_rate_percent: string; gain_per_risk: string; risk_percent: string; trades: string; fall_percent: string };
export const EMPTY_FALL: FallForm = { win_rate_percent: "", gain_per_risk: "", risk_percent: "", trades: "", fall_percent: "" };
export type FallOdds = {
  version: string; trades: number; fall_percent: string; fall_chance_percent: string; usual_fall_percent: string; bad_fall_percent: string;
  usual_losing_streak: number; average_trade_in_risks: string;
  risks: { risk_percent: string; fall_chance_percent: string; middle_result_percent: string; end_below_start_percent: string; typed: boolean }[];
  win_rates: { win_rate_percent: string; fall_chance_percent: string; typed: boolean }[]; limitations: string[];
};

const share = (v: unknown): v is string => dec(v) && units(v) >= 0n && units(v) <= 100n * 10n ** 8n;
const count = (v: unknown) => typeof v === "number" && Number.isInteger(v) && v >= 0;
const oneTyped = (rows: Record<string, unknown>[]) => rows.filter((row) => row.typed === true).length === 1;

/** Refuses an answer that contradicts itself, for example a rare fall that is smaller than the usual one. */
export function validateFallOdds(body: unknown): { ok: true; value: FallOdds } | { ok: false; reason: string } {
  if (!isObj(body) || !Array.isArray(body.risks) || !Array.isArray(body.win_rates)) return { ok: false, reason: "FALL_BODY_INVALID" };
  if (![body.fall_percent, body.fall_chance_percent, body.usual_fall_percent, body.bad_fall_percent].every(share) || !dec(body.average_trade_in_risks)
    || !count(body.trades) || !count(body.usual_losing_streak)) return { ok: false, reason: "FALL_FIELD_INVALID" };
  if (units(String(body.bad_fall_percent)) < units(String(body.usual_fall_percent)) || Number(body.usual_losing_streak) > Number(body.trades)) return { ok: false, reason: "FALL_CONTRADICTS_ITSELF" };
  const { risks, win_rates: rates } = body;
  if (!risks.every((row) => isObj(row) && share(row.risk_percent) && share(row.fall_chance_percent) && dec(row.middle_result_percent) && share(row.end_below_start_percent)) || !oneTyped(risks)
    || !rates.every((row) => isObj(row) && share(row.win_rate_percent) && share(row.fall_chance_percent)) || !oneTyped(rates)) return { ok: false, reason: "FALL_ROW_INVALID" };
  if (!Array.isArray(body.limitations) || !body.limitations.length || !body.limitations.every((l) => typeof l === "string")) return { ok: false, reason: "FALL_LIMITATIONS_MISSING" };
  return { ok: true, value: body as unknown as FallOdds };
}

/** The typed text as the request body. An empty field is left out, so the server asks for it by name. */
export const buildFallRequest = (form: FallForm): Record<string, string> =>
  Object.fromEntries(Object.entries(form).map(([key, value]) => [key, value.trim()]).filter(([, value]) => value));

/** A chance is never rounded to "never": 0.04 is "under 0.1%", and 99.97 is "over 99.9%". */
export function chanceWords(percent: string): string {
  const exact = units(percent);
  if (exact < 10n ** 7n) return "under 0.1%";
  if (exact > 999n * 10n ** 7n) return "over 99.9%";
  const tenths = (exact + 5n * 10n ** 6n) / 10n ** 7n;
  return `${tenths / 10n}.${tenths % 10n}%`;
}

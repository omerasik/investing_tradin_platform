import { dec, isObj, units } from "./rebalance";

/** Stress test: the typed price changes go to the server, which calculates; this file checks the answer. */
export type StressRow = {
  instrument_id: string; symbol: string; value_before: string; price_change_percent: string; change: string; value_after: string;
  part_percent: string; percent_before: string; percent_after: string;
};
export type StressResult = {
  version: string; currency: string; cash: string; value_before: string; value_after: string; change: string; change_percent: string;
  recovery_percent: string | null; oldest_price_day: string | null; newest_price_day: string | null; rows: StressRow[]; limitations: string[];
};

/** Refuses a result whose parts do not add up or that leaves a holding below nothing. */
export function validateStress(body: unknown): { ok: true; value: StressResult } | { ok: false; reason: string } {
  if (!isObj(body) || !Array.isArray(body.rows) || !body.rows.length) return { ok: false, reason: "STRESS_BODY_INVALID" };
  if (!["cash", "value_before", "value_after", "change", "change_percent"].every((key) => dec(body[key]))
    || !(body.recovery_percent === null || dec(body.recovery_percent))) return { ok: false, reason: "STRESS_FIELD_INVALID" };
  if (!Array.isArray(body.limitations) || !body.limitations.length || !body.limitations.every((l) => typeof l === "string")) return { ok: false, reason: "STRESS_LIMITATIONS_MISSING" };
  let [before, after] = [units(String(body.cash)), units(String(body.cash))];
  for (const row of body.rows as unknown[]) {
    if (!isObj(row) || typeof row.instrument_id !== "string" || typeof row.symbol !== "string"
      || !["value_before", "price_change_percent", "change", "value_after", "part_percent", "percent_before", "percent_after"].every((key) => dec(row[key]))) return { ok: false, reason: "STRESS_ROW_INVALID" };
    const [value, change, result] = [units(String(row.value_before)), units(String(row.change)), units(String(row.value_after))];
    if (value + change !== result || result < 0n) return { ok: false, reason: "STRESS_ROW_DOES_NOT_ADD_UP" };
    before += value;
    after += result;
  }
  return before === units(String(body.value_before)) && after === units(String(body.value_after)) && after - before === units(String(body.change))
    ? { ok: true, value: body as unknown as StressResult } : { ok: false, reason: "STRESS_DOES_NOT_ADD_UP" };
}

/** The typed text as the request body. An empty field is left out, so the server asks for it by name. */
export function buildStressRequest(changes: readonly { instrument_id: string; percent: string }[]): Record<string, unknown> {
  return { changes: changes.map((c) => ({ instrument_id: c.instrument_id, percent: c.percent.trim() || undefined })) };
}

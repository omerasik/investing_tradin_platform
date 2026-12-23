/**
 * Rebalancing plan: the form's typed text goes to the server, which calculates; this file checks the answer.
 * Amounts and percentages stay decimal text from end to end.
 */
export type RebalanceReason = { code: string; field: string | null; message: string };
export type RebalanceRow = {
  instrument_id: string; symbol: string; current_value: string; current_percent: string; target_percent: string;
  trade_amount: string; trade_quantity: string | null; price: string | null; value_after: string; percent_after: string;
};
export type RebalancePlan = {
  version: string; currency: string; contribution: string; total_after: string; total_bought: string; total_sold: string;
  cost_percent: string; total_cost: string;
  reaches_targets: boolean; oldest_price_day: string | null; newest_price_day: string | null;
  cash: { before: string; percent_before: string; target_percent: string; after: string; percent_after: string };
  rows: RebalanceRow[]; limitations: string[];
};
export type RebalanceAnswer =
  | { kind: "PLAN"; plan: RebalancePlan }
  | { kind: "REFUSED"; reasons: RebalanceReason[] }
  | { kind: "FAILED"; message: string };
export type RebalanceForm = {
  /** Typed percentages by instrument, in display order. */
  targets: { instrument_id: string; percent: string; whole_units: boolean }[];
  cash_percent: string; contribution: string; cost_percent: string; allow_selling: boolean;
};

const DECIMAL = /^-?\d+(\.\d{1,8})?$/;
const TYPED = /^\d{1,15}(\.\d{1,8})?$/;
export const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
export const dec = (v: unknown): v is string => typeof v === "string" && DECIMAL.test(v);

/** Exact value in units of 1e-8. The caller has checked the text. */
export function units(text: string): bigint {
  const [whole, fraction = ""] = text.replace("-", "").split(".");
  const value = BigInt(whole + fraction.padEnd(8, "0"));
  return text.startsWith("-") ? -value : value;
}

function plain(value: bigint): string {
  const text = value.toString().padStart(9, "0");
  return `${text.slice(0, -8)}.${text.slice(-8)}`.replace(/\.?0+$/, "");
}

/** Refuses a plan whose parts do not add up, that sells unasked or that leaves less than nothing. */
export function validateRebalance(body: unknown, allowSelling: boolean): { ok: true; value: RebalancePlan } | { ok: false; reason: string } {
  if (!isObj(body) || !Array.isArray(body.rows) || !isObj(body.cash) || typeof body.reaches_targets !== "boolean") return { ok: false, reason: "PLAN_BODY_INVALID" };
  const cash = body.cash;
  if (!["contribution", "total_after", "total_bought", "total_sold", "cost_percent", "total_cost"].every((k) => dec(body[k]))
    || !["before", "percent_before", "target_percent", "after", "percent_after"].every((k) => dec(cash[k]))) return { ok: false, reason: "PLAN_FIELD_INVALID" };
  if (!Array.isArray(body.limitations) || !body.limitations.length || !body.limitations.every((l) => typeof l === "string")) return { ok: false, reason: "PLAN_LIMITATIONS_MISSING" };
  const cost = units(String(body.total_cost));
  let after = units(String(cash.after));
  let before = units(String(cash.before)) + units(String(body.contribution));
  if (cost < 0n) return { ok: false, reason: "PLAN_COST_INVALID" };
  if (after < 0n) return { ok: false, reason: "PLAN_SPENDS_TOO_MUCH" };
  for (const row of body.rows as unknown[]) {
    if (!isObj(row) || typeof row.instrument_id !== "string" || typeof row.symbol !== "string"
      || !["current_value", "current_percent", "target_percent", "trade_amount", "value_after", "percent_after"].every((k) => dec(row[k]))
      || !(row.trade_quantity === null || dec(row.trade_quantity))) return { ok: false, reason: "PLAN_ROW_INVALID" };
    const [value, trade, result] = [units(String(row.current_value)), units(String(row.trade_amount)), units(String(row.value_after))];
    if (value + trade !== result || result < 0n) return { ok: false, reason: "PLAN_ROW_DOES_NOT_ADD_UP" };
    if (trade < 0n && !allowSelling) return { ok: false, reason: "PLAN_SELLS_UNASKED" };
    after += result;
    before += value;
  }
  return after === units(String(body.total_after)) && after + cost === before ? { ok: true, value: body as unknown as RebalancePlan } : { ok: false, reason: "PLAN_DOES_NOT_ADD_UP" };
}

export type CalculationAnswer<T> = { kind: "RESULT"; value: T } | { kind: "REFUSED"; reasons: RebalanceReason[] } | { kind: "FAILED"; message: string };

/** The answer of any calculation on a portfolio. `check` decides whether a body may be shown. */
export function readCalculationAnswer<T>(status: number, body: unknown, check: (body: unknown) => { ok: true; value: T } | { ok: false; reason: string }): CalculationAnswer<T> {
  if (status === 200) {
    const checked = check(body);
    return checked.ok ? { kind: "RESULT", value: checked.value } : { kind: "FAILED", message: `The answer was not readable (${checked.reason}). No result is shown.` };
  }
  const detail = isObj(body) ? body.detail : undefined;
  if (status === 422 && isObj(detail) && Array.isArray(detail.reasons) && detail.reasons.length
    && detail.reasons.every((r) => isObj(r) && typeof r.code === "string" && typeof r.message === "string")) return { kind: "REFUSED", reasons: detail.reasons as RebalanceReason[] };
  if (status === 401 || status === 403) return { kind: "FAILED", message: "You are not signed in, or your role may not read this portfolio." };
  if (status === 404) return { kind: "FAILED", message: "This portfolio no longer exists. Reload the page." };
  if (status === 429) return { kind: "FAILED", message: "Too many requests in one minute. Wait a moment, then calculate again." };
  if (status === 422) return { kind: "FAILED", message: "The request was not accepted. Reload the page and enter the numbers again." };
  return { kind: "FAILED", message: "The portfolio service did not answer." };
}

export function readRebalanceAnswer(status: number, body: unknown, allowSelling: boolean): RebalanceAnswer {
  const answer = readCalculationAnswer(status, body, (value) => validateRebalance(value, allowSelling));
  return answer.kind === "RESULT" ? { kind: "PLAN", plan: answer.value } : answer;
}

/** The typed text as the request body. An empty field is left out, so the server asks for it by name. */
export function buildRebalanceRequest(form: RebalanceForm): Record<string, unknown> {
  const text = (value: string) => value.trim() || undefined;
  return {
    targets: form.targets.map((t) => ({ instrument_id: t.instrument_id, percent: text(t.percent), whole_units: t.whole_units })),
    cash_percent: text(form.cash_percent), contribution: text(form.contribution), cost_percent: text(form.cost_percent), allow_selling: form.allow_selling,
  };
}

/** What the typed percentages add up to and what is left to 100. Empty fields count as nothing; null when one is no number. */
export function percentSum(values: readonly string[]): { sum: string; left: string | null; over: string | null } | null {
  const typed = values.map((v) => v.trim()).filter(Boolean);
  if (!typed.every((v) => TYPED.test(v))) return null;
  const sum = typed.reduce((total, v) => total + units(v), 0n);
  const left = 100n * 10n ** 8n - sum;
  return { sum: plain(sum), left: left > 0n ? plain(left) : null, over: left < 0n ? plain(-left) : null };
}

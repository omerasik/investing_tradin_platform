/**
 * All portfolios in one currency. The server converts; this file checks the answer and the rate form. Amounts and
 * rates stay decimal text from end to end.
 */
export type ExchangeRate = { rate_id: string; currency: string; quote_currency: string; rate: string; as_of: string; source: string; source_note: string };
export type CombinedRow = {
  portfolio_id: string; name: string; currency: string; own_value: string | null; rate: ExchangeRate | null;
  value: string | null; weight: string | null; unavailable_reason: string | null;
};
export type CombinedPortfolios = {
  version: string; currency: string; total_value: string | null; unavailable_reasons: string[]; missing_rates: string[];
  oldest_day: string | null; newest_day: string | null; rows: CombinedRow[];
};

const DECIMAL = /^\d+(\.\d+)?$/;
export const CURRENCY = /^[A-Z]{3}$/;
const DAY = /^\d{4}-\d{2}-\d{2}$/;
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const amount = (v: unknown) => v === null || (typeof v === "string" && DECIMAL.test(v));

/** Refuses a body whose total does not follow from its rows: a sum with a missing part must never be shown. */
export function validateCombined(body: unknown, currency: string): { ok: true; value: CombinedPortfolios } | { ok: false; reason: string } {
  if (!isObj(body) || !Array.isArray(body.rows) || !Array.isArray(body.missing_rates) || !Array.isArray(body.unavailable_reasons)) return { ok: false, reason: "COMBINED_BODY_INVALID" };
  if (body.currency !== currency) return { ok: false, reason: "COMBINED_CURRENCY_MISMATCH" };
  if (!amount(body.total_value)) return { ok: false, reason: "COMBINED_TOTAL_INVALID" };
  let complete = body.rows.length > 0;
  for (const row of body.rows as unknown[]) {
    if (!isObj(row) || typeof row.portfolio_id !== "string" || typeof row.name !== "string" || !CURRENCY.test(String(row.currency))
      || !amount(row.own_value) || !amount(row.value) || !amount(row.weight)) return { ok: false, reason: "COMBINED_ROW_INVALID" };
    if ((row.value === null) !== (typeof row.unavailable_reason === "string")) return { ok: false, reason: "COMBINED_ROW_WITHOUT_REASON" };
    const rate = row.rate;
    if (rate !== null && (!isObj(rate) || typeof rate.rate !== "string" || !DECIMAL.test(rate.rate) || !DAY.test(String(rate.as_of)) || typeof rate.source_note !== "string"
      || rate.source !== "USER_PROVIDED_UNVERIFIED" || [rate.currency, rate.quote_currency].sort().join() !== [row.currency, currency].sort().join())) return { ok: false, reason: "COMBINED_RATE_INVALID" };
    if (row.value !== null && row.currency !== currency && rate === null && /[1-9]/.test(String(row.own_value))) return { ok: false, reason: "COMBINED_VALUE_WITHOUT_RATE" };
    complete &&= row.value !== null;
  }
  if ((body.total_value !== null) !== complete) return { ok: false, reason: "COMBINED_TOTAL_WITHOUT_EVERY_PART" };
  return { ok: true, value: body as unknown as CombinedPortfolios };
}

/** The currency most portfolios use; for a tie, the one of the oldest portfolio. */
export function usualCurrency(currencies: readonly string[]): string | null {
  const count = (code: string) => currencies.filter((item) => item === code).length;
  return currencies.reduce<string | null>((best, code) => (best === null || count(code) > count(best) ? code : best), null);
}

export type RateForm = { currency: string; quote_currency: string; rate: string; as_of: string; source_note: string };

/** Client-side mirror of the server rules; the server stays the authority. */
export function buildRatePayload(form: RateForm, today: string): { payload: RateForm } | { error: string } {
  const rate = form.rate.trim();
  if (/^\d+\.\d{9,}$/.test(rate)) return { error: "A rate can have up to 8 decimals. Enter the rate the other way round to keep it exact." };
  if (!/^\d{1,15}(\.\d{1,8})?$/.test(rate) || !/[1-9]/.test(rate)) return { error: "Enter a positive rate, for example 1.0825." };
  if (!DAY.test(form.as_of) || form.as_of > today) return { error: "Enter the date of the rate. It cannot be in the future." };
  if (!form.source_note.trim()) return { error: "Say where you read the rate, for example the central bank's website." };
  return { payload: { ...form, rate, source_note: form.source_note.trim() } };
}

/**
 * Valuation calculator contract. The server calculates; the browser only sends the typed text and shows the answer.
 *
 * Numbers are decimal STRINGS end to end and are never converted here. An answer that breaks the contract is refused
 * whole, so a wrong value can not be shown because one field was read loosely.
 */
import type { FundamentalsView } from "./fundamentals-workspace.ts";

export const VALUATION_VERSION = "valuation-calculator-v1";
export const MAX_SCENARIOS = 5;
const UNSIGNED = /^\d+\.\d+$/;
const SIGNED = /^-?\d+\.\d+$/;

export type Reason = { code: string; field: string | null; message: string };
export type ValuationYear = { year: number; cash_flow: string; present_value: string };
export type ScenarioResult = {
  name: string; growth_percent: string; terminal_growth_percent: string; required_return_percent: string; value_per_share: string;
  total_value: string; forecast_value: string; value_after_forecast: string; after_forecast_percent: string;
  value_above_price_percent: string | null; growth_assumed_by_price_percent: string | null; growth_assumed_reason: string | null; years: ValuationYear[];
};
export type Valuation = {
  calculation_version: string; free_cash_flow: string; shares_outstanding: string; forecast_years: number; price: string | null;
  scenarios: ScenarioResult[]; limitations: string[];
};
export type ValuationAnswer = { kind: "VALUE"; value: Valuation } | { kind: "REFUSED"; reasons: Reason[] } | { kind: "FAILED"; message: string };

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown, pattern: RegExp) => typeof v === "string" && pattern.test(v);
const ASSUMED_REASONS = ["PRICE_BELOW_ANY_GROWTH", "PRICE_ABOVE_ANY_GROWTH"];

function scenarioProblem(row: unknown, years: number, priced: boolean): string | null {
  if (!isObj(row) || typeof row.name !== "string" || !row.name) return "SCENARIO_INVALID";
  for (const k of ["required_return_percent", "value_per_share", "total_value", "forecast_value", "value_after_forecast", "after_forecast_percent"])
    if (!text(row[k], UNSIGNED)) return `SCENARIO_FIELD_INVALID:${k}`;
  for (const k of ["growth_percent", "terminal_growth_percent"]) if (!text(row[k], SIGNED)) return `SCENARIO_FIELD_INVALID:${k}`;
  // What the price assumes is a number or a named reason with a price, and neither without one.
  const assumed = text(row.growth_assumed_by_price_percent, SIGNED) && row.growth_assumed_reason === null;
  const named = row.growth_assumed_by_price_percent === null && ASSUMED_REASONS.includes(row.growth_assumed_reason as string);
  const none = row.growth_assumed_by_price_percent === null && row.growth_assumed_reason === null && row.value_above_price_percent === null;
  if (priced ? !(text(row.value_above_price_percent, SIGNED) && (assumed || named)) : !none) return "SCENARIO_PRICE_FIELDS_INVALID";
  if (!Array.isArray(row.years) || row.years.length !== years || !row.years.every((y, i) =>
    isObj(y) && y.year === i + 1 && text(y.cash_flow, UNSIGNED) && text(y.present_value, UNSIGNED))) return "SCENARIO_YEARS_INVALID";
  return null;
}

export function validateValuation(body: unknown): { ok: true; value: Valuation } | { ok: false; reason: string } {
  if (!isObj(body)) return { ok: false, reason: "VALUATION_BODY_NOT_AN_OBJECT" };
  if (body.calculation_version !== VALUATION_VERSION) return { ok: false, reason: "VALUATION_VERSION_UNSUPPORTED" };
  for (const k of ["free_cash_flow", "shares_outstanding"]) if (!text(body[k], UNSIGNED)) return { ok: false, reason: `VALUATION_FIELD_INVALID:${k}` };
  if (body.price !== null && !text(body.price, UNSIGNED)) return { ok: false, reason: "VALUATION_FIELD_INVALID:price" };
  if (!Number.isInteger(body.forecast_years) || (body.forecast_years as number) < 1) return { ok: false, reason: "VALUATION_FIELD_INVALID:forecast_years" };
  if (!Array.isArray(body.scenarios) || body.scenarios.length === 0) return { ok: false, reason: "VALUATION_SCENARIOS_MISSING" };
  for (const row of body.scenarios as unknown[]) {
    const reason = scenarioProblem(row, body.forecast_years as number, body.price !== null);
    if (reason) return { ok: false, reason };
  }
  // What the method leaves out must reach the reader with every value.
  if (!Array.isArray(body.limitations) || body.limitations.length === 0 || !body.limitations.every((l) => typeof l === "string"))
    return { ok: false, reason: "VALUATION_LIMITATIONS_MISSING" };
  return { ok: true, value: body as unknown as Valuation };
}

/** Turn one HTTP answer of the valuation route into what the page shows. */
export function readValuationAnswer(status: number, body: unknown): ValuationAnswer {
  if (status === 200) {
    const checked = validateValuation(body);
    return checked.ok ? { kind: "VALUE", value: checked.value } : { kind: "FAILED", message: `The answer was not readable (${checked.reason}). No result is shown.` };
  }
  const detail = isObj(body) ? body.detail : undefined;
  if (status === 422 && isObj(detail) && detail.code === "VALUATION_REFUSED" && Array.isArray(detail.reasons) && detail.reasons.length > 0
    && detail.reasons.every((r) => isObj(r) && typeof r.code === "string" && typeof r.message === "string" && (r.field === null || typeof r.field === "string")))
    return { kind: "REFUSED", reasons: detail.reasons as Reason[] };
  if (status === 401 || status === 403) return { kind: "FAILED", message: "You are not signed in, or your role may not use the calculator." };
  if (status === 429) return { kind: "FAILED", message: "Too many requests in one minute. Wait a moment, then calculate again." };
  if (status === 422) return { kind: "FAILED", message: "The request was not accepted. Check the numbers you entered." };
  return { kind: "FAILED", message: "The calculation service did not answer." };
}

export type ScenarioForm = { name: string; growth_percent: string; terminal_growth_percent: string; required_return_percent: string };
export type ValuationForm = { free_cash_flow: string; shares_outstanding: string; forecast_years: string; price: string; scenarios: ScenarioForm[] };
export const emptyScenario = (name: string): ScenarioForm => ({ name, growth_percent: "", terminal_growth_percent: "", required_return_percent: "" });
export const EMPTY_VALUATION: ValuationForm = { free_cash_flow: "", shares_outstanding: "", forecast_years: "", price: "", scenarios: [emptyScenario("Base case")] };

export const SCENARIO_LABELS: Record<Exclude<keyof ScenarioForm, "name">, string> = {
  growth_percent: "Growth per year", terminal_growth_percent: "Growth after that", required_return_percent: "Required return",
};

/** The first unused "Scenario N", so that a new scenario never repeats a name. */
export function nextScenarioName(scenarios: ScenarioForm[]): string {
  const used = new Set(scenarios.map((s) => s.name.trim().toLowerCase()));
  let n = scenarios.length + 1;
  while (used.has(`scenario ${n}`)) n += 1;
  return `Scenario ${n}`;
}

/** Labels of the inputs still empty, in form order. The share price is the only optional one. The server checks again. */
export function missingValuationInputs(form: ValuationForm): string[] {
  const missing: string[] = [];
  const need = (label: string, value: string) => { if (!value.trim()) missing.push(label); };
  need("Free cash flow", form.free_cash_flow);
  need("Shares outstanding", form.shares_outstanding);
  need("Forecast years", form.forecast_years);
  form.scenarios.forEach((s, index) => {
    const who = s.name.trim() || `Scenario ${index + 1}`;
    need(`${who}: name`, s.name);
    for (const key of Object.keys(SCENARIO_LABELS) as (keyof typeof SCENARIO_LABELS)[]) need(`${who}: ${SCENARIO_LABELS[key].toLowerCase()}`, s[key]);
  });
  return missing;
}

/** The typed text as the request body. An empty field is left out, never replaced by a value. */
export function buildValuationRequest(form: ValuationForm): Record<string, unknown> {
  const filled = (row: Record<string, string>) => Object.fromEntries(Object.entries(row).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
  const { scenarios, ...rest } = form;
  return { ...filled(rest), scenarios: scenarios.map((s) => filled(s)) };
}

export type FiledValue = { value: string; period: string } | { value: null; reason: string };
export type FiledInputs = { instrumentId: string; name: string; currency: string | null; synthetic: boolean; cashFlow: FiledValue; shares: FiledValue };

/**
 * The two inputs a filing can supply, from the latest annual report only. A missing one keeps the engine's reason code.
 * The share count is the diluted average of that year: it covers the same period as the cash flow and counts promised shares.
 */
export function filedInputs(view: FundamentalsView): FiledInputs {
  const latest = view.periods.annual[0];
  const flow = latest?.ratios.find((r) => r.ratio_id === "free_cash_flow");
  const shares = latest?.line_items.find((i) => i.line_item === "WEIGHTED_SHARES_DILUTED");
  const plain = (value: string) => (value.includes(".") ? value.replace(/\.?0+$/, "") : value);
  const period = latest ? `year to ${latest.period_end}` : "";
  return {
    instrumentId: view.instrument_id, name: view.symbol ?? view.instrument_id, currency: flow?.currency ?? null, synthetic: view.synthetic_demo,
    cashFlow: flow?.state === "AVAILABLE" && flow.value ? { value: plain(flow.value), period } : { value: null, reason: flow?.reasons[0] ?? "INPUT_MISSING" },
    shares: shares?.state === "AVAILABLE" && shares.value ? { value: plain(shares.value), period } : { value: null, reason: shares?.reason ?? "INPUT_MISSING" },
  };
}

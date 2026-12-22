/**
 * Trade planner contract. The server calculates; the browser only sends the typed text and shows the answer.
 *
 * Numbers are decimal STRINGS end to end and are never converted here. An answer that breaks the contract is
 * refused whole, so a wrong size can not be shown because one field was read loosely.
 */
export const PLAN_VERSION = "trade-planner-v1";
export const MAX_TARGETS = 10;
const UNSIGNED = /^\d+\.\d+$/;
const SIGNED = /^-?\d+\.\d+$/;

export type PlanReason = { code: string; field: string | null; message: string };
export type PlanCosts = { entry_fee: string; exit_fee: string; slippage: string; total: string };
export type PlanTarget = {
  price: string; close_percent: string; quantity: string; gross_gain: string; net_gain: string; net_reward_to_risk: string;
};
export type TradePlan = {
  calculation_version: string; side: "LONG" | "SHORT"; quantity: string; notional: string; margin: string;
  leverage: string | null; capital_needed: string; risk_amount: string; risk_unused: string; loss_at_stop: string;
  loss_at_stop_percent_of_equity: string; gross_loss_at_stop: string; gain_at_targets: string; gross_gain_at_targets: string;
  gross_reward_to_risk: string; net_reward_to_risk: string; break_even_win_rate_percent: string | null; break_even_price: string;
  costs_at_stop: PlanCosts; costs_at_targets: PlanCosts; targets: PlanTarget[]; warnings: PlanReason[]; limitations: string[];
};
export type PlanAnswer =
  | { kind: "PLAN"; plan: TradePlan }
  | { kind: "REFUSED"; reasons: PlanReason[] }
  | { kind: "FAILED"; message: string };

const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
const text = (v: unknown, pattern: RegExp) => typeof v === "string" && pattern.test(v);
const reasonsValid = (v: unknown): v is PlanReason[] => Array.isArray(v) && v.every((r) =>
  isObj(r) && typeof r.code === "string" && typeof r.message === "string" && (r.field === null || typeof r.field === "string"));
const costsValid = (v: unknown) => isObj(v) && ["entry_fee", "exit_fee", "slippage", "total"].every((k) => text(v[k], UNSIGNED));

export function validateTradePlan(body: unknown): { ok: true; value: TradePlan } | { ok: false; reason: string } {
  if (!isObj(body)) return { ok: false, reason: "PLAN_BODY_NOT_AN_OBJECT" };
  if (body.calculation_version !== PLAN_VERSION) return { ok: false, reason: "PLAN_VERSION_UNSUPPORTED" };
  if (body.side !== "LONG" && body.side !== "SHORT") return { ok: false, reason: "PLAN_SIDE_INVALID" };
  for (const k of ["quantity", "notional", "margin", "capital_needed", "risk_amount", "risk_unused", "loss_at_stop",
    "loss_at_stop_percent_of_equity", "gross_loss_at_stop", "gross_gain_at_targets", "gross_reward_to_risk", "break_even_price"])
    if (!text(body[k], UNSIGNED)) return { ok: false, reason: `PLAN_FIELD_INVALID:${k}` };
  for (const k of ["gain_at_targets", "net_reward_to_risk"])
    if (!text(body[k], SIGNED)) return { ok: false, reason: `PLAN_FIELD_INVALID:${k}` };
  for (const k of ["leverage", "break_even_win_rate_percent"])
    if (body[k] !== null && !text(body[k], UNSIGNED)) return { ok: false, reason: `PLAN_FIELD_INVALID:${k}` };
  if (!costsValid(body.costs_at_stop) || !costsValid(body.costs_at_targets)) return { ok: false, reason: "PLAN_COSTS_INVALID" };
  if (!Array.isArray(body.targets) || body.targets.length === 0) return { ok: false, reason: "PLAN_TARGETS_MISSING" };
  for (const t of body.targets as unknown[]) {
    if (!isObj(t) || !["price", "close_percent", "quantity", "gross_gain"].every((k) => text(t[k], UNSIGNED))
      || !text(t.net_gain, SIGNED) || !text(t.net_reward_to_risk, SIGNED)) return { ok: false, reason: "PLAN_TARGET_INVALID" };
  }
  if (!reasonsValid(body.warnings)) return { ok: false, reason: "PLAN_WARNINGS_INVALID" };
  // The gap and liquidation statements must reach the reader with every plan.
  if (!Array.isArray(body.limitations) || body.limitations.length === 0 || !body.limitations.every((l) => typeof l === "string"))
    return { ok: false, reason: "PLAN_LIMITATIONS_MISSING" };
  return { ok: true, value: body as unknown as TradePlan };
}

/** Turn one HTTP answer of the planner route into what the page shows. */
export function readPlanAnswer(status: number, body: unknown): PlanAnswer {
  if (status === 200) {
    const checked = validateTradePlan(body);
    return checked.ok ? { kind: "PLAN", plan: checked.value } : { kind: "FAILED", message: `The answer was not readable (${checked.reason}). No result is shown.` };
  }
  const detail = isObj(body) ? body.detail : undefined;
  if (status === 422 && isObj(detail) && detail.code === "TRADE_PLAN_REFUSED" && reasonsValid(detail.reasons) && detail.reasons.length > 0)
    return { kind: "REFUSED", reasons: detail.reasons };
  if (status === 401 || status === 403) return { kind: "FAILED", message: "You are not signed in, or your role may not use the planner." };
  if (status === 429) return { kind: "FAILED", message: "Too many requests in one minute. Wait a moment, then calculate again." };
  if (status === 422) return { kind: "FAILED", message: "The request was not accepted. Check the numbers you entered." };
  return { kind: "FAILED", message: "The calculation service did not answer." };
}

export type RiskMode = "percent" | "amount";
export type PlanForm = {
  side: "" | "LONG" | "SHORT"; risk_mode: RiskMode; risk: string; targets: { price: string; close_percent: string }[];
  entry_price: string; stop_price: string; equity: string; entry_fee_percent: string; exit_fee_percent: string; slippage_percent: string;
  quantity_step: string; minimum_notional: string; contract_multiplier: string; leverage: string;
};
export type PlanTextField = Exclude<keyof PlanForm, "side" | "risk_mode" | "risk" | "targets">;

export const EMPTY_FORM: PlanForm = {
  side: "", risk_mode: "percent", risk: "", targets: [{ price: "", close_percent: "" }], entry_price: "", stop_price: "", equity: "",
  entry_fee_percent: "", exit_fee_percent: "", slippage_percent: "", quantity_step: "", minimum_notional: "", contract_multiplier: "", leverage: "",
};

export const FIELD_LABELS: Record<PlanTextField, string> = {
  entry_price: "Entry price", stop_price: "Stop price", equity: "Account equity", entry_fee_percent: "Entry fee",
  exit_fee_percent: "Exit fee", slippage_percent: "Slippage", quantity_step: "Quantity step", minimum_notional: "Minimum notional",
  contract_multiplier: "Contract multiplier", leverage: "Leverage",
};

/** Labels of the inputs still empty, in form order. Leverage is the only optional one. The server checks again. */
export function missingInputs(form: PlanForm): string[] {
  const missing: string[] = [];
  const need = (label: string, value: string) => { if (!value.trim()) missing.push(label); };
  need("Side", form.side);
  need(FIELD_LABELS.entry_price, form.entry_price);
  need(FIELD_LABELS.stop_price, form.stop_price);
  form.targets.forEach((target, index) => {
    need(`Target ${index + 1} price`, target.price);
    need(`Target ${index + 1} share`, target.close_percent);
  });
  need(FIELD_LABELS.equity, form.equity);
  need("Risk per trade", form.risk);
  for (const name of ["entry_fee_percent", "exit_fee_percent", "slippage_percent", "quantity_step", "minimum_notional", "contract_multiplier"] as const)
    need(FIELD_LABELS[name], form[name]);
  return missing;
}

/** The typed text as the request body. An empty field is left out, never replaced by a value. */
export function buildPlanRequest(form: PlanForm): Record<string, unknown> {
  const body: Record<string, unknown> = {};
  const put = (key: string, value: string) => { if (value.trim()) body[key] = value.trim(); };
  put("side", form.side);
  for (const name of Object.keys(FIELD_LABELS) as PlanTextField[]) put(name, form[name]);
  put(form.risk_mode === "percent" ? "risk_percent" : "risk_amount", form.risk);
  body.targets = form.targets.map((target) => {
    const item: Record<string, string> = {};
    if (target.price.trim()) item.price = target.price.trim();
    if (target.close_percent.trim()) item.close_percent = target.close_percent.trim();
    return item;
  });
  return body;
}

/** The form control a server reason belongs to: all three risk names are one input on the page. */
export function reasonControl(field: string | null): string | null {
  return field === "risk_percent" || field === "risk_amount" ? "risk" : field;
}

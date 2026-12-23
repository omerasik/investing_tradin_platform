/**
 * Rebalance planner contract. The server calculates both plans; the browser sends the typed text and shows the answer.
 *
 * Numbers are decimal STRINGS end to end. An answer that breaks the contract is refused whole.
 */
import { isObj, readCalculationAnswer, type CalculationAnswer, type Checked } from "./calculation-answer";
import type { PortfolioView } from "./personal-portfolio";

export const REBALANCE_VERSION = "rebalance-planner-v1";
export const MAX_HOLDINGS = 40;
const UNSIGNED = /^\d+(\.\d+)?$/;

export type PlanRow = {
  name: string; action: "BUY" | "SELL" | "NONE"; units: string; amount: string; cost: string;
  quantity_after: string; value_after: string; share_after_percent: string;
};
export type RebalancePlan = {
  rows: PlanRow[]; trades: number; total_cost: string; cash_after: string; cash_share_after_percent: string; total_after: string; largest_gap_percent: string;
};
export type Rebalance = {
  calculation_version: string; total_before: string; free_cash: string; free_cash_share_percent: string; cash_target_percent: string; largest_gap_percent: string;
  holdings: { name: string; value: string; share_percent: string; target_percent: string }[];
  new_money_only: RebalancePlan; buy_and_sell: RebalancePlan; limitations: string[];
};

const numbers = (row: Record<string, unknown>, keys: string[]) => keys.every((k) => typeof row[k] === "string" && UNSIGNED.test(row[k] as string));

function planProblem(plan: unknown, names: string[], sells: boolean): string | null {
  if (!isObj(plan) || !Array.isArray(plan.rows) || !Number.isInteger(plan.trades)
    || !numbers(plan, ["total_cost", "cash_after", "cash_share_after_percent", "total_after", "largest_gap_percent"])) return "PLAN_INVALID";
  if (plan.rows.length !== names.length) return "PLAN_ROWS_INCOMPLETE";
  for (const [i, row] of (plan.rows as unknown[]).entries()) {
    if (!isObj(row) || row.name !== names[i] || !numbers(row, ["units", "amount", "cost", "quantity_after", "value_after", "share_after_percent"])) return "PLAN_ROW_INVALID";
    // A plan that promises not to sell must never show a sale.
    if (!["BUY", "NONE", ...(sells ? ["SELL"] : [])].includes(row.action as string)) return "PLAN_ACTION_INVALID";
  }
  return null;
}

export function validateRebalance(body: unknown): Checked<Rebalance> {
  if (!isObj(body)) return { ok: false, reason: "REBALANCE_BODY_NOT_AN_OBJECT" };
  if (body.calculation_version !== REBALANCE_VERSION) return { ok: false, reason: "REBALANCE_VERSION_UNSUPPORTED" };
  if (!numbers(body, ["total_before", "free_cash", "free_cash_share_percent", "cash_target_percent", "largest_gap_percent"])) return { ok: false, reason: "REBALANCE_FIELD_INVALID" };
  if (!Array.isArray(body.holdings) || body.holdings.length === 0
    || !body.holdings.every((h) => isObj(h) && typeof h.name === "string" && numbers(h, ["value", "share_percent", "target_percent"]))) return { ok: false, reason: "REBALANCE_HOLDINGS_INVALID" };
  const names = (body.holdings as { name: string }[]).map((h) => h.name);
  const reason = planProblem(body.new_money_only, names, false) ?? planProblem(body.buy_and_sell, names, true);
  if (reason) return { ok: false, reason };
  if (!Array.isArray(body.limitations) || body.limitations.length === 0 || !body.limitations.every((l) => typeof l === "string")) return { ok: false, reason: "REBALANCE_LIMITATIONS_MISSING" };
  return { ok: true, value: body as unknown as Rebalance };
}

export const readRebalanceAnswer = (status: number, body: unknown): CalculationAnswer<Rebalance> => readCalculationAnswer(status, body, "REBALANCE_REFUSED", validateRebalance);

/** ``held`` rows come from the portfolio and keep their name, quantity and price; the others are typed. */
export type HoldingForm = { name: string; quantity: string; price: string; priceDay: string | null; target_percent: string; whole_units: boolean; held: boolean };
export type RebalanceForm = { new_money: string; cost_percent: string; cash_target_percent: string; holdings: HoldingForm[] };
export const newHolding = (): HoldingForm => ({ name: "", quantity: "0", price: "", priceDay: null, target_percent: "", whole_units: false, held: false });

const plain = (value: string) => (value.includes(".") ? value.replace(/\.?0+$/, "") : value);

/** The portfolio as the starting point. Targets, new money and cost stay empty: only the owner can state them. */
export function formFrom(view: PortfolioView): RebalanceForm {
  return {
    new_money: "", cost_percent: "", cash_target_percent: "",
    holdings: view.snapshot.holdings.map((h) => ({
      name: h.symbol, quantity: plain(h.quantity), price: h.price === null ? "" : plain(h.price), priceDay: h.price_as_of?.slice(0, 10) ?? null, target_percent: "",
      whole_units: !plain(h.quantity).includes("."), held: true, // a holding without a part of a unit is assumed to trade whole; the box can be changed
    })),
  };
}

export function missingRebalanceInputs(form: RebalanceForm): string[] {
  const missing: string[] = [];
  const need = (label: string, value: string) => { if (!value.trim()) missing.push(label); };
  need("New money", form.new_money);
  need("Trading cost", form.cost_percent);
  form.holdings.forEach((h, index) => {
    const who = h.name.trim() || `Holding ${index + 1}`;
    if (!h.held) { need(`${who}: name`, h.name); need(`${who}: price`, h.price); }
    need(`${who}: target percentage`, h.target_percent);
  });
  need("Cash: target percentage", form.cash_target_percent);
  if (form.holdings.length === 0) missing.push("At least one holding");
  return missing;
}

export function buildRebalanceRequest(form: RebalanceForm, cash: string): Record<string, unknown> {
  const filled = (row: Record<string, string>) => Object.fromEntries(Object.entries(row).map(([k, v]) => [k, v.trim()]).filter(([, v]) => v));
  return {
    ...filled({ cash: plain(cash), new_money: form.new_money, cost_percent: form.cost_percent, cash_target_percent: form.cash_target_percent }),
    holdings: form.holdings.map((h) => ({ ...filled({ name: h.name, quantity: h.quantity, price: h.price, target_percent: h.target_percent }), whole_units: h.whole_units })),
  };
}

/** The targets typed so far, added exactly; null while one of them is not a plain number. */
export function targetSum(form: RebalanceForm): string | null {
  let units = 0n;
  for (const raw of [...form.holdings.map((h) => h.target_percent), form.cash_target_percent]) {
    const value = raw.trim();
    if (!value) continue;
    const match = /^(\d{1,12})(?:\.(\d{1,8}))?$/.exec(value);
    if (!match) return null;
    units += BigInt(match[1] + (match[2] ?? "").padEnd(8, "0"));
  }
  const digits = units.toString().padStart(9, "0");
  return plain(`${digits.slice(0, -8)}.${digits.slice(-8)}`);
}

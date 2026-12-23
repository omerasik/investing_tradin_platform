import { dec, isObj, units } from "./rebalance";

/** Liquidation price: the typed position goes to the server, which calculates; this file checks the answer. */
export type LiquidationForm = {
  side: "LONG" | "SHORT" | ""; entry_price: string; quantity: string; contract_multiplier: string; margin: string;
  maintenance_percent: string; maintenance_deduction: string; liquidation_fee_percent: string; stop_price: string;
};
export const EMPTY_LIQUIDATION: LiquidationForm = {
  side: "", entry_price: "", quantity: "", contract_multiplier: "", margin: "", maintenance_percent: "", maintenance_deduction: "", liquidation_fee_percent: "", stop_price: "",
};
export type Liquidation = {
  version: string; side: "LONG" | "SHORT"; liquidation_price: string | null; distance_percent: string | null; position_value: string; leverage: string; needed_at_entry: string;
  stop: { price: string; before_liquidation: boolean; room_percent: string | null; margin_to_reach: string } | null; limitations: string[];
};

const amount = (v: unknown): v is string => dec(v) && units(v) >= 0n;

/** Refuses an answer whose stop statement contradicts its own liquidation price. */
export function validateLiquidation(body: unknown): { ok: true; value: Liquidation } | { ok: false; reason: string } {
  if (!isObj(body) || (body.side !== "LONG" && body.side !== "SHORT")) return { ok: false, reason: "LIQUIDATION_BODY_INVALID" };
  const { liquidation_price: price, distance_percent: distance, stop } = body;
  if (![body.position_value, body.leverage, body.needed_at_entry].every(amount) || !(price === null || amount(price)) || !(distance === null || amount(distance))
    || (price === null) !== (distance === null)) return { ok: false, reason: "LIQUIDATION_FIELD_INVALID" };
  if (stop !== null) {
    if (!isObj(stop) || !amount(stop.price) || !amount(stop.margin_to_reach) || typeof stop.before_liquidation !== "boolean" || !(stop.room_percent === null || amount(stop.room_percent))) return { ok: false, reason: "LIQUIDATION_STOP_INVALID" };
    const first = price === null || (body.side === "LONG" ? units(stop.price) > units(price) : units(stop.price) < units(price));
    if (first !== stop.before_liquidation) return { ok: false, reason: "LIQUIDATION_STOP_CONTRADICTS" };
  }
  if (!Array.isArray(body.limitations) || !body.limitations.length || !body.limitations.every((l) => typeof l === "string")) return { ok: false, reason: "LIQUIDATION_LIMITATIONS_MISSING" };
  return { ok: true, value: body as unknown as Liquidation };
}

/** The typed text as the request body. An empty field is left out, so the server asks for it by name. */
export function buildLiquidationRequest(form: LiquidationForm): Record<string, string> {
  return Object.fromEntries(Object.entries(form).map(([key, value]) => [key, value.trim()]).filter(([, value]) => value));
}

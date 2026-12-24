/** Price levels the reader wants to be told about. The server checks them against the recorded closes; this file checks the answer and words it. */
import { dec, isObj } from "./rebalance";

export type PriceAlert = {
  alert_id: string; instrument_id: string; symbol: string; direction: "ABOVE" | "BELOW"; level: string; level_now: string | null; currency: string; set_at: string;
  state: "WAITING" | "REACHED" | "NOT_CHECKED"; reason: string | null; reached_day: string | null; reached_close: string | null; reached_at: string | null;
  last_close: string | null; checked_until: string | null; days_without_price: number;
};

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const text = (v: unknown): v is string => typeof v === "string" && v !== "";
const day = (v: unknown): v is string => typeof v === "string" && DAY.test(v);

/** Refuses an answer that contradicts itself: an alert that is reached without its day, or by a close on the wrong side of the level. */
export function validatePriceAlerts(body: unknown): { ok: true; value: PriceAlert[] } | { ok: false; reason: string } {
  const no = (reason: string) => ({ ok: false as const, reason });
  if (!isObj(body) || body.version !== "personal-price-alerts-v1") return no("PRICE_ALERTS_VERSION_UNSUPPORTED");
  if (!Array.isArray(body.alerts)) return no("PRICE_ALERTS_BODY_INVALID");
  const alerts = body.alerts as PriceAlert[];
  for (const a of alerts) {
    if (!isObj(a) || ![a.alert_id, a.instrument_id, a.symbol, a.currency, a.set_at].every(text) || !["ABOVE", "BELOW"].includes(a.direction) || !dec(a.level)
      || !Number.isInteger(a.days_without_price)) return no("PRICE_ALERT_INVALID");
    if (a.state === "NOT_CHECKED") { if (!text(a.reason) || a.reached_day !== null) return no("PRICE_ALERT_WITHOUT_A_REASON"); continue; }
    if (!["WAITING", "REACHED"].includes(a.state) || !dec(a.level_now) || !dec(a.last_close) || !day(a.checked_until)) return no("PRICE_ALERT_INVALID");
    if ((a.state === "REACHED") !== (a.reached_day !== null)) return no("PRICE_ALERT_WITHOUT_ITS_DAY");
    if (a.state === "REACHED" && (!day(a.reached_day) || !dec(a.reached_close)
      || (a.direction === "ABOVE" ? Number(a.reached_close) < Number(a.level_now) : Number(a.reached_close) > Number(a.level_now)))) return no("PRICE_ALERT_REACHED_BY_A_WRONG_CLOSE");
  }
  if (new Set(alerts.map((a) => a.alert_id)).size !== alerts.length) return no("PRICE_ALERT_TWICE");
  return { ok: true, value: alerts };
}

export const alertRule = (a: Pick<PriceAlert, "direction">) => (a.direction === "ABOVE" ? "or higher" : "or lower");

/** What to tell the reader when a change was refused. */
export function alertRefusal(detail: unknown): string {
  switch (detail) {
    case "level_is_the_last_close": return "That is the last close already. Choose a higher or a lower price.";
    case "too_many_price_alerts": return "Not saved: there is no room for more alerts. Remove one first.";
    case "no_recorded_price_of_this_share": case "no_price_known_at_this_date": return "Not saved: no price of this one is recorded.";
    case "share_prices_not_connected": case "share_prices_not_readable": return "Not saved: the recorded prices cannot be read.";
    default: return "Not saved. Try again.";
  }
}

/** The typed price as the server takes it, or null when it is not one. A comma is read as the decimal sign only when it is the only mark. */
export function typedLevel(value: string): string | null {
  const plain = value.trim();
  const level = /^\d+,\d{1,2}$/.test(plain) ? plain.replace(",", ".") : plain;
  return /^\d{1,11}(\.\d{1,8})?$/.test(level) && Number(level) > 0 ? level : null;
}

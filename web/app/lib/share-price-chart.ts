/** The recorded daily prices of one share or fund. The server calculates; this file checks the answer and words it. */
import { dec, isObj } from "./rebalance";

export type SharePriceBar = { day: string; open: string; high: string; low: string; close: string; volume: string };
export type SharePriceRange = { name: string; start: string; change: string };
export type SharePriceChart = {
  state: "AVAILABLE" | "UNAVAILABLE"; reason: string | null; instrument_id: string; symbol: string;
  currency: string | null; provider: string | null; invented: boolean | null;
  bars: SharePriceBar[]; ranges: SharePriceRange[]; splits: { day: string; ratio: string }[]; missing: string[];
};

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const day = (v: unknown): v is string => typeof v === "string" && DAY.test(v);
const text = (v: unknown): v is string => typeof v === "string" && v !== "";
export const RANGE_NAME: Record<string, string> = { "3M": "3 months", "6M": "6 months", "1Y": "1 year", ALL: "All" };

/** Refuses an answer that contradicts itself: bars out of order, a price outside its own day, a range without its first day. */
export function validateSharePriceChart(body: unknown, instrumentId: string): { ok: true; value: SharePriceChart } | { ok: false; reason: string } {
  const no = (reason: string) => ({ ok: false as const, reason });
  if (!isObj(body) || body.version !== "share-price-chart-v1") return no("PRICE_CHART_VERSION_UNSUPPORTED");
  if (body.instrument_id !== instrumentId || !text(body.symbol)) return no("PRICES_OF_ANOTHER_INSTRUMENT");
  if (![body.bars, body.ranges, body.splits, body.missing].every(Array.isArray)) return no("PRICE_CHART_BODY_INVALID");
  const { bars, ranges, splits, missing } = body as unknown as SharePriceChart;
  if (body.state === "UNAVAILABLE") return text(body.reason) && bars.length + ranges.length === 0 ? { ok: true, value: body as unknown as SharePriceChart } : no("PRICE_CHART_WITHOUT_A_REASON");
  if (body.state !== "AVAILABLE" || body.reason !== null || !text(body.currency) || !text(body.provider) || typeof body.invented !== "boolean" || bars.length === 0) return no("PRICE_CHART_BODY_INVALID");
  if (!bars.every((bar, i) => isObj(bar) && day(bar.day) && (i === 0 || bars[i - 1].day < bar.day) && [bar.open, bar.high, bar.low, bar.close, bar.volume].every((v) => dec(v))
    && Number(bar.low) > 0 && Number(bar.volume) >= 0 && [bar.open, bar.close].every((v) => Number(bar.low) <= Number(v) && Number(v) <= Number(bar.high)))) return no("PRICE_BAR_INVALID");
  const days = new Set(bars.map((bar) => bar.day));
  if (!ranges.every((range) => isObj(range) && text(range.name) && days.has(range.start) && dec(range.change)) || ranges.at(-1)?.name !== "ALL" || ranges.at(-1)?.start !== bars[0].day) return no("PRICE_RANGE_INVALID");
  if (!splits.every((split) => isObj(split) && day(split.day) && dec(split.ratio)) || !missing.every((d) => day(d) && !days.has(d))) return no("PRICE_CHART_BODY_INVALID");
  return { ok: true, value: body as unknown as SharePriceChart };
}

/** Why there is no chart, and what to do about it. */
export function noChartText(reason: string): string {
  switch (reason) {
    case "SHARE_PRICES_NOT_CONNECTED": return "No recorded share prices are connected. Start the terminal with python scripts/my_terminal.py: it asks for your price account once and records the prices.";
    case "SHARE_PRICES_NOT_READABLE": return "The recorded prices cannot be read, or their licence has ended. Record them again.";
    case "NO_RECORDED_PRICE_OF_THIS_SHARE": return "The price record does not have this one.";
    case "NO_PRICE_KNOWN_AT_THIS_DATE": return "The prices were not recorded yet on the chosen day. Show the latest to see them.";
    default: return `${reason.replaceAll("_", " ").toLowerCase()}.`;
  }
}

/** "2 for 1" for a split into more shares, "1 for 10" for one into fewer; the plain number when it is neither. */
export function splitText(ratio: string): string {
  if (/^\d+$/.test(ratio)) return `${ratio} for 1`;
  const inverse = 1 / Number(ratio);
  return Math.abs(inverse - Math.round(inverse)) < 1e-5 && inverse > 1 ? `1 for ${Math.round(inverse)}` : `${ratio} for 1`;
}

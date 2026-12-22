/**
 * Pure logic for the Home page's market rows. Prices are the recorded daily candles exactly as the
 * server returned them; the change is exact integer arithmetic on two of those closes and exists
 * only when they are consecutive, complete days. Nothing is estimated, filled or carried forward.
 */
import { changeFraction } from "./format-decimal";

export type HomeCandle = { open_at: string; close_at: string; close: string; complete: boolean };

export type MarketDay = {
  /** Last complete daily close, as recorded. */
  close: string;
  closedAt: string;
  /** Change from the previous day's close, or null when that day is missing or incomplete. */
  change: string | null;
  /** Up to ``SPARK_DAYS`` closes, oldest first; null marks a missing or incomplete day. */
  spark: (number | null)[];
};

export const SPARK_DAYS = 30;
const DAY_MS = 86_400_000;

export function marketDay(candles: readonly HomeCandle[]): MarketDay | null {
  const complete = candles.filter((candle) => candle.complete);
  const last = complete.at(-1);
  if (!last) return null;
  const byOpen = new Map(complete.map((candle) => [Date.parse(candle.open_at), candle]));
  const lastOpen = Date.parse(last.open_at);
  const previous = byOpen.get(lastOpen - DAY_MS);
  const firstOpen = Math.min(...byOpen.keys());
  const days = Math.min(SPARK_DAYS, Math.round((lastOpen - firstOpen) / DAY_MS) + 1);
  const spark = Array.from({ length: days }, (_, index) => {
    const candle = byOpen.get(lastOpen - (days - 1 - index) * DAY_MS);
    return candle ? Number(candle.close) : null;
  });
  return { close: last.close, closedAt: last.close_at, change: previous ? changeFraction(previous.close, last.close) : null, spark };
}

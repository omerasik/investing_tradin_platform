/** Replay of a recorded chart: which candles are shown. Positions are candle indexes; nothing here reads a price. */
export const REPLAY_SPEEDS = [1, 2, 5, 10] as const;

/** Where a replay begins: at the inspected candle, otherwise halfway. At least one later candle is left to reveal. */
export function replayStart(length: number, inspected: number | null): number {
  return Math.max(0, Math.min(inspected ?? Math.floor(length / 2), length - 2));
}

/** The position after a step, kept inside the recorded candles. */
export function replayStep(position: number, by: number, length: number): number {
  return Math.max(0, Math.min(position + by, length - 1));
}

/** The items up to and including the cutoff. Items are in time order; without a cutoff all of them. */
export function upTo<T extends { time: unknown }>(items: T[], cutoff: number | null): T[] {
  if (cutoff === null) return items;
  let low = 0; let high = items.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if ((items[middle].time as number) <= cutoff) low = middle + 1; else high = middle;
  }
  return items.slice(0, low);
}

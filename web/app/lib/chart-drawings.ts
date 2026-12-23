/**
 * Lines the reader draws on a chart. They live in the reader's browser, per price series, and are only drawn: no
 * figure, signal or order is taken from them. A point is a time and a price, so a line stays in place on another
 * timeframe and when earlier candles are loaded.
 */
export type DrawingPoint = { time: number; price: string };
export type Drawing = { id: string; kind: "LEVEL"; price: string } | { id: string; kind: "TREND"; from: DrawingPoint; to: DrawingPoint };
export type DrawingTool = Drawing["kind"];

export const MAX_DRAWINGS = 50;
export const drawingsKey = (series: string) => `chart-drawings-v1:${series}`;

const PRICE = /^\d{1,16}(\.\d{1,16})?$/;
const isObj = (value: unknown): value is Record<string, unknown> => typeof value === "object" && value !== null;
const isPrice = (value: unknown): value is string => typeof value === "string" && PRICE.test(value) && Number(value) > 0;
const isPoint = (value: unknown): value is DrawingPoint => isObj(value) && Number.isSafeInteger(value.time) && Number(value.time) >= 0 && isPrice(value.price);

function isDrawing(value: unknown): value is Drawing {
  if (!isObj(value) || typeof value.id !== "string" || !value.id) return false;
  if (value.kind === "LEVEL") return isPrice(value.price);
  return value.kind === "TREND" && isPoint(value.from) && isPoint(value.to) && value.from.time !== value.to.time;
}

/** The stored lines; anything that is not one is left out, so a damaged entry never breaks the chart. */
export function parseDrawings(stored: string | null): Drawing[] {
  if (!stored) return [];
  try {
    const value: unknown = JSON.parse(stored);
    return Array.isArray(value) ? value.filter(isDrawing).slice(0, MAX_DRAWINGS) : [];
  } catch { return []; }
}

/** A trend line from two points in either order, or null when they lie on the same candle. */
export function trendLine(id: string, a: DrawingPoint, b: DrawingPoint): Drawing | null {
  if (a.time === b.time) return null;
  return a.time < b.time ? { id, kind: "TREND", from: a, to: b } : { id, kind: "TREND", from: b, to: a };
}

/** A price read from the chart, with the decimals the price axis shows; null at or below zero. */
export function drawnPrice(value: number | null, decimals: number): string | null {
  if (value === null || !Number.isFinite(value)) return null;
  const text = value.toFixed(decimals);
  return isPrice(text) ? text : null;
}

/**
 * Where a time lies among the drawn slots, as a fraction of a slot. Outside of them it is continued with the candle
 * width; without a known width such a time has no place and the result is null.
 */
export function slotOf(times: readonly number[], time: number, step: number | null): number | null {
  if (times.length === 0) return null;
  let low = 0; let high = times.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (times[middle] <= time) low = middle + 1; else high = middle;
  }
  const index = low - 1;
  if (index >= 0 && times[index] === time) return index;
  if (step === null) return null;
  if (index < 0) return (time - times[0]) / step;
  const width = index + 1 < times.length ? times[index + 1] - times[index] : step;
  return index + (time - times[index]) / width;
}

/** What a replay may show: a trend line appears once its later end has been reached. */
export function drawingsUpTo(drawings: Drawing[], cutoff: number | null): Drawing[] {
  return cutoff === null ? drawings : drawings.filter((item) => item.kind === "LEVEL" || item.to.time <= cutoff);
}

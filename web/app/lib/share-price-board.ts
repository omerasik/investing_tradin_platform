/** The newest recorded close of every share and fund. The server calculates; this file checks the answer and orders the rows. */
import { dec, isObj } from "./rebalance";

export type SharePriceRow = {
  instrument_id: string; symbol: string; currency: string; day: string; close: string;
  day_change: string | null; change_3m: string | null; change_1y: string | null; trend: (string | null)[];
};
export type SharePriceBoard = {
  state: "AVAILABLE" | "UNAVAILABLE"; reason: string | null; provider: string | null; invented: boolean | null; newest: string | null; rows: SharePriceRow[];
};

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const text = (v: unknown): v is string => typeof v === "string" && v !== "";
const change = (v: unknown) => v === null || dec(v);

/** Refuses an answer that contradicts itself: two rows of one share, a line that does not end at the close shown, a row newer than the board. */
export function validateSharePriceBoard(body: unknown): { ok: true; value: SharePriceBoard } | { ok: false; reason: string } {
  const no = (reason: string) => ({ ok: false as const, reason });
  if (!isObj(body) || body.version !== "share-price-board-v1") return no("PRICE_BOARD_VERSION_UNSUPPORTED");
  if (!Array.isArray(body.rows)) return no("PRICE_BOARD_BODY_INVALID");
  const { rows, newest } = body as unknown as SharePriceBoard;
  if (body.state === "UNAVAILABLE") return text(body.reason) && rows.length === 0 ? { ok: true, value: body as unknown as SharePriceBoard } : no("PRICE_BOARD_WITHOUT_A_REASON");
  if (body.state !== "AVAILABLE" || body.reason !== null || !text(body.provider) || typeof body.invented !== "boolean" || rows.length === 0) return no("PRICE_BOARD_BODY_INVALID");
  if (!rows.every((row) => isObj(row) && text(row.instrument_id) && text(row.symbol) && text(row.currency) && text(row.day) && DAY.test(row.day)
    && dec(row.close) && Number(row.close) > 0 && [row.day_change, row.change_3m, row.change_1y].every(change)
    && Array.isArray(row.trend) && row.trend.every(change) && row.trend.at(-1) === row.close)) return no("PRICE_ROW_INVALID");
  if (new Set(rows.map((row) => row.instrument_id)).size !== rows.length) return no("PRICE_ROW_TWICE");
  if (newest !== rows.reduce((latest, row) => (row.day > latest ? row.day : latest), "")) return no("PRICE_BOARD_DAY_INVALID");
  return { ok: true, value: body as unknown as SharePriceBoard };
}

/** The largest move of the day first, up or down; rows without one come last, by symbol. */
export function largestMoves(rows: readonly SharePriceRow[]): SharePriceRow[] {
  const size = (row: SharePriceRow) => (row.day_change === null ? -1 : Math.abs(Number(row.day_change)));
  return [...rows].sort((a, b) => size(b) - size(a) || a.symbol.localeCompare(b.symbol));
}

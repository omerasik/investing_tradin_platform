"use client";

/**
 * Instrument lookup for the command palette, through the same GET-only authority proxy the pages
 * use. The server does the matching; an unavailable search says so and is never shown as "no match".
 */
import { useEffect, useState } from "react";

export type InstrumentHit = { id: string; href: string; title: string; detail: string; synthetic: boolean };
export type InstrumentSearch = { state: "IDLE" | "LOADING" | "READY" | "UNAVAILABLE"; items: InstrumentHit[] };

type Row = { instrument_id: string; canonical_symbol: string; asset_class: string; venue: string; lifecycle_status: string; synthetic_demo: boolean };

export const INSTRUMENT_SEARCH_LIMIT = 8;
const SETTLE_MS = 120;
const IDLE: InstrumentSearch = { state: "IDLE", items: [] };

const sentence = (code: string) => `${code.slice(0, 1)}${code.slice(1).toLowerCase().replaceAll("_", " ")}`;

export function instrumentHits(rows: readonly Row[]): InstrumentHit[] {
  return rows.map((row) => ({
    id: `instrument:${row.instrument_id}`,
    // A company opens on its fundamentals; anything else on its instrument record.
    href: row.asset_class === "EQUITY"
      ? `/instruments/${encodeURIComponent(row.instrument_id)}/fundamentals`
      : `/instruments?query=${encodeURIComponent(row.canonical_symbol)}&selected=${encodeURIComponent(row.instrument_id)}`,
    title: row.canonical_symbol,
    detail: [row.asset_class === "ETF" ? "ETF" : sentence(row.asset_class), row.venue, row.lifecycle_status === "ACTIVE" ? null : row.lifecycle_status.toLowerCase()]
      .filter(Boolean).join(" · "),
    synthetic: row.synthetic_demo,
  }));
}

export async function searchInstruments(query: string, signal: AbortSignal, fetcher: typeof fetch = fetch): Promise<InstrumentSearch> {
  const parameters = new URLSearchParams({ query, limit: String(INSTRUMENT_SEARCH_LIMIT), offset: "0" });
  const target = encodeURIComponent(`/operator-dashboard/instruments?${parameters}`);
  const response = await fetcher(`/api/authorities?target=${target}`, { cache: "no-store", signal });
  if (!response.ok) return { state: "UNAVAILABLE", items: [] };
  const body = (await response.json()) as { items?: Row[] };
  return Array.isArray(body.items) ? { state: "READY", items: instrumentHits(body.items) } : { state: "UNAVAILABLE", items: [] };
}

/** Searches once typing settles; an answer to an older query is dropped. */
export function useInstrumentSearch(query: string): InstrumentSearch {
  const text = query.trim();
  const [answer, setAnswer] = useState<{ text: string; result: InstrumentSearch }>({ text: "", result: IDLE });
  useEffect(() => {
    if (!text) return;
    const controller = new AbortController();
    const timer = setTimeout(() => {
      searchInstruments(text, controller.signal)
        .catch((): InstrumentSearch => ({ state: "UNAVAILABLE", items: [] }))
        .then((result) => { if (!controller.signal.aborted) setAnswer({ text, result }); });
    }, SETTLE_MS);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [text]);
  if (!text) return IDLE;
  // While a longer query is being answered, the previous hits stay visible so the list does not flicker.
  return answer.text === text ? answer.result : { state: "LOADING", items: answer.result.items };
}

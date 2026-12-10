/**
 * Pure presentation logic for the market overview and the local dataset watchlist. No I/O, no prices:
 * every field is copied from the chart catalogue or the sealed historical-dataset list, and anything
 * that cannot be joined stays UNAVAILABLE / unverified (fail closed).
 */
import type { ChartSeriesRef } from "./data-access";
import type { HistoricalDataset } from "../operator-contracts";

export type OverviewRow = {
  key: string;
  instrument: string;
  frameKind: string;
  timeframes: string[];
  lastBarAt: string | null;
  ageText: string;
  /** Raw backend classification of the joined dataset; null when no sealed dataset matches. */
  classification: string | null;
  /** Synthetic flag of the joined dataset, or the fixture flag of the whole page; synthetic always wins. */
  syntheticFlag: boolean;
  tierCeiling: string;
  window: string | null;
};

export function ageText(from: string | null | undefined, to: string): string {
  if (!from) return "UNAVAILABLE";
  const hours = (Date.parse(to) - Date.parse(from)) / 3_600_000;
  if (Number.isNaN(hours)) return "UNAVAILABLE";
  if (hours < 0) return "UNAVAILABLE (bar after render time)";
  return hours >= 48 ? `${Math.floor(hours / 24)} days` : `${Math.floor(hours)} hours`;
}

export function overviewRows(
  catalog: readonly ChartSeriesRef[],
  datasets: readonly HistoricalDataset[],
  nowIso: string,
  /** Page-wide fixture flag, or a per-series predicate when real and synthetic series coexist. */
  syntheticFixture: boolean | ((item: ChartSeriesRef) => boolean),
): OverviewRow[] {
  const byId = new Map<string, HistoricalDataset>();
  for (const dataset of datasets) byId.set(dataset.dataset_version_id, dataset);
  return catalog.map((item) => {
    const dataset = byId.get(item.dataset_version_id);
    const lastBarAt = item.window?.last_bar_close_at ?? null;
    return {
      key: item.manifest_hash,
      instrument: item.instrument ?? item.label,
      frameKind: item.frame_kind,
      timeframes: item.timeframes,
      lastBarAt,
      ageText: ageText(lastBarAt, nowIso),
      classification: dataset?.evidence_classification ?? null,
      syntheticFlag: (typeof syntheticFixture === "function" ? syntheticFixture(item) : syntheticFixture) || dataset?.synthetic_demo === true,
      tierCeiling: item.tier_ceiling,
      window: item.window ? `${item.window.first_utc_day}..${item.window.last_utc_day}` : null,
    };
  });
}

export const WATCHLIST_STORAGE_KEY = "trade-platform.local-dataset-watchlist.v1";
export const WATCHLIST_MAX = 50;

/** Parse stored JSON into a de-duplicated list of manifest hashes; anything malformed becomes empty. */
export function parseWatchlist(raw: string | null | undefined): string[] {
  if (!raw) return [];
  try {
    const value: unknown = JSON.parse(raw);
    if (!Array.isArray(value)) return [];
    const out: string[] = [];
    for (const entry of value) {
      if (typeof entry === "string" && /^[A-Za-z0-9_:.-]{1,128}$/.test(entry) && !out.includes(entry)) out.push(entry);
      if (out.length >= WATCHLIST_MAX) break;
    }
    return out;
  } catch {
    return [];
  }
}

export function toggleWatch(list: readonly string[], key: string): string[] {
  if (list.includes(key)) return list.filter((entry) => entry !== key);
  return list.length >= WATCHLIST_MAX ? [...list] : [...list, key];
}

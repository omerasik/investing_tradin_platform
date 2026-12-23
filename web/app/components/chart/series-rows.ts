import { type ChartSeriesRef } from "../../lib/data-access";
import type { HistoricalDataset } from "../../operator-contracts";
import { evidenceClass } from "../../lib/evidence-class";
import { ageText } from "../../lib/terminal-overview";
import type { SeriesRow } from "./series-table";

/** Which kind of data a frame holds, from its published frame kind: never inferred from a label. */
const FRAME_SOURCE: Record<string, string> = {
  T2_ARCHIVE_OHLCV_1M: "Public trade archive",
  OHLCV: "Exchange history, downloaded later",
  T4_OHLCV_1M: "Our own recorder (recorded, not streamed)",
};

export function frameSource(item: ChartSeriesRef, synthetic: boolean): string {
  if (synthetic) return "Generated research fixture";
  const source = FRAME_SOURCE[item.frame_kind] ?? "Unrecognised kind of data";
  return item.window ? `${source}, research window` : source;
}

export const TIMEFRAME_NAME: Record<string, string> = { "1m": "1-minute", "1h": "1-hour", "4h": "4-hour", "1d": "Daily" };
export const STEP_SECONDS: Record<string, number> = { "1m": 60, "1h": 3_600, "4h": 14_400, "1d": 86_400 };
export const DEFAULT_TIMEFRAME = process.env.TRADE_PLATFORM_LITE === "1" ? "1h" : "1d";
const CLASS_ORDER: Record<string, number> = { REAL: 0, RECOVERED: 1, UNVERIFIED: 1, CONFLICT: 1, SYNTHETIC: 2 };

/** The catalogue as the chart pages list it: real market history first. */
export function seriesRows(catalog: readonly ChartSeriesRef[], datasets: readonly HistoricalDataset[], isSynthetic: (item: ChartSeriesRef) => boolean,
  evidenceTime: string, href: (item: ChartSeriesRef) => string): SeriesRow[] {
  return catalog.map((item) => {
    const dataset = datasets.find((d) => d.dataset_version_id === item.dataset_version_id);
    const synthetic = isSynthetic(item);
    const syntheticFlag = synthetic || dataset?.synthetic_demo === true;
    const lastBarAt = item.window?.last_bar_close_at ?? null;
    return {
      key: item.manifest_hash, href: href(item),
      name: synthetic && item.window ? `${item.instrument} ${item.window.first_utc_day} to ${item.window.last_utc_day}` : item.label,
      source: `${item.instrument ? `${item.instrument}. ` : ""}${frameSource(item, synthetic)}`,
      classification: dataset?.evidence_classification ?? null, syntheticFlag,
      lastBarAt, age: lastBarAt ? ageText(lastBarAt, evidenceTime) : null, timeframes: item.timeframes, ceiling: item.tier_ceiling,
      order: CLASS_ORDER[evidenceClass(dataset?.evidence_classification, syntheticFlag)],
    };
  }).sort((a, b) => a.order - b.order);
}

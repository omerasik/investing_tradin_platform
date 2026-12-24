import { isSyntheticTerminalFixture } from "../../dashboard-config";
import type { getAllHistoricalDatasets, getChartSeriesCatalog } from "../../lib/data-access";
import { syntheticSeriesPredicate } from "../../lib/series-evidence";
import { seriesRows } from "../chart/series-rows";
import type { BuilderSeries } from "./strategy-builder";

/** Markets that never close. The hours of other series are not recorded, and the server refuses them. */
const CONTINUOUS = new Set(["T2_ARCHIVE_OHLCV_1M", "T4_OHLCV_1M"]);

/** The recorded prices that rules can be tested on, real market history first. */
export function builderSeries(catalog: Awaited<ReturnType<typeof getChartSeriesCatalog>>, datasets: Awaited<ReturnType<typeof getAllHistoricalDatasets>>, evidenceTime: string): BuilderSeries[] {
  const items = catalog.state === "AVAILABLE" ? catalog.value.items.filter((item) => CONTINUOUS.has(item.frame_kind) && item.timeframes.length > 0) : [];
  const known = datasets.state === "AVAILABLE" ? datasets.value.items : [];
  return seriesRows(items, known, syntheticSeriesPredicate(known, isSyntheticTerminalFixture()), evidenceTime, (item) => `/chart?series=${item.manifest_hash}`)
    .map((row) => ({ id: row.key, name: row.name, source: row.source, synthetic: row.syntheticFlag, timeframes: [...row.timeframes], chart: row.href }));
}

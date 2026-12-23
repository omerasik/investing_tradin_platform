import React from "react";
import { getAllHistoricalDatasets, getChartSeriesCatalog, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { isSyntheticTerminalFixture } from "../../../dashboard-config";
import { syntheticSeriesPredicate } from "../../../lib/series-evidence";
import { seriesRows } from "../../../components/chart/series-rows";
import { StrategyBuilder, type BuilderSeries } from "../../../components/strategy-builder/strategy-builder";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";

export const dynamic = "force-dynamic";
export const metadata = { title: "Strategy builder" };

/** Markets that never close. The hours of other series are not recorded, and the server refuses them. */
const CONTINUOUS = new Set(["T2_ARCHIVE_OHLCV_1M", "T4_OHLCV_1M"]);

export default async function StrategyBuilderPage() {
  const ctx = await getWorkspaceContext();
  const [catalog, datasets] = await Promise.all([getChartSeriesCatalog(ctx), getAllHistoricalDatasets(ctx)]);
  const items = catalog.state === "AVAILABLE" ? catalog.value.items.filter((item) => CONTINUOUS.has(item.frame_kind) && item.timeframes.length > 0) : [];
  const known = datasets.state === "AVAILABLE" ? datasets.value.items : [];
  const series: BuilderSeries[] = seriesRows(items, known, syntheticSeriesPredicate(known, isSyntheticTerminalFixture()), ctx.evidenceTime, (item) => `/chart?series=${item.manifest_hash}`)
    .map((row) => ({ id: row.key, name: row.name, source: row.source, synthetic: row.syntheticFlag, timeframes: [...row.timeframes], chart: row.href }));
  return (
    <div className="workspace-container" data-testid="strategy-builder-page">
      <WorkspaceToolbar
        title="Strategy builder"
        subtitle="Put rules together and see what they would have done with recorded prices. This is a calculation only: nothing is saved and nothing is traded."
      />
      {series.length > 0 ? <StrategyBuilder series={series} />
        : <StateNotice title="No prices to test on">
          {catalog.state !== "AVAILABLE" ? unreadText(catalog)
            : "The builder needs recorded prices of a market that never closes. None are stored here yet. They appear on their own once a price history has been added."}
        </StateNotice>}
    </div>
  );
}

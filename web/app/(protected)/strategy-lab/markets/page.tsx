import React from "react";
import { getAllHistoricalDatasets, getChartSeriesCatalog, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { builderSeries } from "../../../components/strategy-builder/builder-series";
import { MarketsBuilder } from "../../../components/strategy-builder/markets-builder";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";

export const dynamic = "force-dynamic";
export const metadata = { title: "Several markets" };

export default async function MarketsPage() {
  const ctx = await getWorkspaceContext();
  const [catalog, datasets] = await Promise.all([getChartSeriesCatalog(ctx), getAllHistoricalDatasets(ctx)]);
  const series = builderSeries(catalog, datasets, ctx.evidenceTime);
  return (
    <div className="workspace-container" data-testid="markets-builder-page">
      <WorkspaceToolbar
        title="Several markets"
        subtitle="Rank markets and hold the best ones, or trade one market against another, with one account. This is a calculation only. Nothing is traded or saved."
      />
      {series.length > 1 ? <MarketsBuilder series={series} />
        : <StateNotice title="Not enough markets to test on">
          {catalog.state !== "AVAILABLE" ? unreadText(catalog)
            : "This needs recorded prices of at least two markets that never close. They appear here on their own once their price histories have been added."}
        </StateNotice>}
    </div>
  );
}

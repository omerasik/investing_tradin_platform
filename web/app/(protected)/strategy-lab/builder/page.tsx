import React from "react";
import { FUTURES_LIMITS, ResearchLimits } from "../../../components/research-results/limits";
import { getAllHistoricalDatasets, getChartSeriesCatalog, getSavedTest, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { builderFormOf } from "../../../lib/strategy-builder";
import { isUuid } from "../../../lib/strategy-log";
import { builderSeries } from "../../../components/strategy-builder/builder-series";
import { StrategyBuilder } from "../../../components/strategy-builder/strategy-builder";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { titled } from "../../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Strategy builder");

export default async function StrategyBuilderPage({ searchParams }: { searchParams?: Promise<{ from?: string | string[] }> }) {
  const from = (await searchParams)?.from;
  const ctx = await getWorkspaceContext();
  const [catalog, datasets, saved] = await Promise.all([getChartSeriesCatalog(ctx), getAllHistoricalDatasets(ctx), typeof from === "string" && isUuid(from) ? getSavedTest(ctx, from) : null]);
  const series = builderSeries(catalog, datasets, ctx.evidenceTime);
  const form = saved?.state === "AVAILABLE" ? builderFormOf(saved.value.test.request) : null;
  // Prices that are gone cannot be chosen again; the reader picks others.
  const initial = form && (series.some((item) => item.id === form.series) ? form : { ...form, series: "", timeframe: "" });
  return (
    <div className="workspace-container" data-testid="strategy-builder-page">
      <WorkspaceToolbar
        title="Strategy builder"
        subtitle="Put rules together and see what they would have done with recorded prices. This is a calculation only and nothing is traded. You decide what is saved."
      />
      <ResearchLimits items={FUTURES_LIMITS} />
      {from && !initial ? <StateNotice tone="warning" title="The saved test could not be opened here" className="mb-4">{form === null && saved?.state === "AVAILABLE" ? "This form cannot show its rules." : "It could not be read."} You can start with new rules.</StateNotice> : null}
      {series.length > 0 ? <StrategyBuilder key={initial ? String(from) : "new"} series={series} initial={initial ?? undefined} />
        : <StateNotice title="No prices to test on">
          {catalog.state !== "AVAILABLE" ? unreadText(catalog)
            : "The builder needs recorded prices of a market that never closes. None are stored here yet. They appear on their own once a price history has been added."}
        </StateNotice>}
    </div>
  );
}

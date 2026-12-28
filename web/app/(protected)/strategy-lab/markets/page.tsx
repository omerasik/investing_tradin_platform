import React from "react";
import { FUTURES_LIMITS, ResearchLimits } from "../../../components/research-results/limits";
import { getAllHistoricalDatasets, getChartSeriesCatalog, getSavedTest, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { marketsFormOf } from "../../../lib/market-strategies";
import { isUuid } from "../../../lib/strategy-log";
import { builderSeries } from "../../../components/strategy-builder/builder-series";
import { MarketsBuilder } from "../../../components/strategy-builder/markets-builder";
import { StateNotice } from "../../../components/ui/panel";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { titled } from "../../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Several markets");

export default async function MarketsPage({ searchParams }: { searchParams?: Promise<{ from?: string | string[] }> }) {
  const from = (await searchParams)?.from;
  const ctx = await getWorkspaceContext();
  const [catalog, datasets, saved] = await Promise.all([getChartSeriesCatalog(ctx), getAllHistoricalDatasets(ctx), typeof from === "string" && isUuid(from) ? getSavedTest(ctx, from) : null]);
  const series = builderSeries(catalog, datasets, ctx.evidenceTime);
  const form = saved?.state === "AVAILABLE" ? marketsFormOf(saved.value.test.request) : null;
  // Prices that are gone cannot be chosen again; the reader picks others.
  const initial = form && (form.markets.every((id) => series.some((item) => item.id === id)) ? form : { ...form, markets: form.markets.filter((id) => series.some((item) => item.id === id)), timeframe: "" });
  return (
    <div className="workspace-container" data-testid="markets-builder-page">
      <WorkspaceToolbar
        title="Several markets"
        subtitle="Rank markets and hold the best ones, or trade one market against another, with one account. This is a calculation only. Nothing is traded. You decide what is saved."
      />
      <ResearchLimits items={FUTURES_LIMITS} />
      {from && !initial ? <StateNotice tone="warning" title="The saved test could not be opened here" className="mb-4">{form === null && saved?.state === "AVAILABLE" ? "This form cannot show its rules." : "It could not be read."} You can start with new rules.</StateNotice> : null}
      {series.length > 1 ? <MarketsBuilder key={initial ? String(from) : "new"} series={series} initial={initial ?? undefined} />
        : <StateNotice title="Not enough markets to test on">
          {catalog.state !== "AVAILABLE" ? unreadText(catalog)
            : "This needs recorded prices of at least two markets that never close. They appear here on their own once their price histories have been added."}
        </StateNotice>}
    </div>
  );
}

import React from "react";
import Link from "next/link";
import { ArrowUpRight, Plus, X } from "lucide-react";
import { OriginBadge } from "../../../components/browse";
import { ChartControls } from "../../../components/chart/chart-controls";
import { DEFAULT_TIMEFRAME, seriesRows, STEP_SECONDS, TIMEFRAME_NAME } from "../../../components/chart/series-rows";
import type { SeriesRow } from "../../../components/chart/series-table";
import { MarketChart } from "../../../components/market-chart";
import { buttonClass } from "../../../components/ui/button";
import { StateNotice } from "../../../components/ui/panel";
import { Popover } from "../../../components/ui/popover";
import { WorkspaceToolbar } from "../../../components/workspace-toolbar";
import { isSyntheticTerminalFixture } from "../../../dashboard-config";
import { freeTimeframe, layoutHref, MAX_PANELS, parseLayout, replacePanel, type ChartPanel } from "../../../lib/chart-layout";
import { defaultChartSeries } from "../../../lib/chart-selection";
import { CHART_TIMEFRAMES, getAllHistoricalDatasets, getChartCandles, getChartSeriesCatalog, getWorkspaceContext, unreadText } from "../../../lib/data-access";
import { formatPrice } from "../../../lib/format-decimal";
import { syntheticSeriesPredicate } from "../../../lib/series-evidence";
import { ageText } from "../../../lib/terminal-overview";
import { titled } from "../../../lib/page-title";

export const dynamic = "force-dynamic";
export const generateMetadata = titled("Charts side by side");

/** Fewer candles than the single chart, because up to four are read at once. */
const CANDLES = 500;
const ICON = "inline-flex size-8 shrink-0 items-center justify-center rounded-md text-fg-muted hover:bg-surface-2 hover:text-fg [&_svg]:size-4";

export default async function ChartComparePage({ searchParams }: { searchParams?: Promise<Record<string, string | string[] | undefined>> }) {
  const requested = parseLayout((await searchParams)?.c);
  const ctx = await getWorkspaceContext();
  const [catalogResult, datasetsResult] = await Promise.all([getChartSeriesCatalog(ctx), getAllHistoricalDatasets(ctx)]);
  const catalog = catalogResult.state === "AVAILABLE" ? catalogResult.value.items : [];
  const datasets = datasetsResult.state === "AVAILABLE" ? datasetsResult.value.items : [];
  const isSynthetic = syntheticSeriesPredicate(datasets, isSyntheticTerminalFixture());
  const served = (hash: string) => catalog.find((item) => item.manifest_hash === hash)?.timeframes ?? [];

  let panels = requested.panels.filter((panel) => served(panel.series).includes(panel.timeframe));
  const missing = requested.dropped + requested.panels.length - panels.length;
  if (requested.panels.length === 0) {
    // Without a choice: the series the chart page opens with, in its two longest candle lengths.
    const preferred = defaultChartSeries(catalog, datasets, isSynthetic);
    if ("series" in preferred) panels = CHART_TIMEFRAMES.filter((id) => preferred.series.timeframes.includes(id)).slice(-2).map((timeframe) => ({ series: preferred.series.manifest_hash, timeframe }));
  }
  const candles = await Promise.all(panels.map((panel) => getChartCandles(ctx, { manifestHash: panel.series, timeframe: panel.timeframe, limit: CANDLES })));

  /** The page with one chart replaced. */
  const swap = (index: number, next: ChartPanel) => layoutHref(replacePanel(panels, index, next));
  // Only series that declare a bar length have candles that can be placed next to others.
  const rowsFor = (href: (hash: string, timeframes: string[]) => string | null): SeriesRow[] => seriesRows(catalog, datasets, isSynthetic, ctx.evidenceTime, (item) => href(item.manifest_hash, item.timeframes) ?? "")
    .filter((row) => row.href);
  const addable = rowsFor((hash, timeframes) => {
    const timeframe = freeTimeframe(hash, timeframes, panels, DEFAULT_TIMEFRAME);
    return timeframe && layoutHref([...panels, { series: hash, timeframe }]);
  });

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Charts side by side" subtitle="Up to four charts of recorded prices, for several candle lengths or instruments. The address keeps your choice, so you can bookmark it. Never live prices." />
      <div className="relative z-10 mb-3 flex flex-wrap items-center gap-3">
        {panels.length < MAX_PANELS && addable.length > 0 ? (
          <Popover key={layoutHref(panels)} data-testid="add-chart" summaryClassName={buttonClass({ className: "cursor-pointer" })}
            panelClassName="absolute inset-x-0 top-full z-20 mt-1 max-h-[60vh] overflow-y-auto rounded-lg border border-line bg-surface p-1 shadow-pop sm:right-auto sm:w-[400px]"
            summary={<><Plus aria-hidden="true" className="size-3.5" />Add a chart</>}>
            <ul className="ui m-0 list-none p-0" aria-label="Series to add">
              {addable.map((row) => (
                <li key={row.key}>
                  <Link href={row.href} className="flex items-center justify-between gap-3 rounded-md px-2.5 py-2 text-sm no-underline hover:bg-surface-2">
                    <span className="min-w-0">
                      <span className="block truncate font-medium text-fg">{row.name}</span>
                      <span className="block truncate text-xs text-fg-subtle">{row.source}</span>
                    </span>
                    <OriginBadge classification={row.classification} syntheticFlag={row.syntheticFlag} />
                  </Link>
                </li>
              ))}
            </ul>
          </Popover>
        ) : null}
        <span className="text-sm text-fg-muted">{panels.length === MAX_PANELS ? `${MAX_PANELS} charts is the most this page shows.` : null}</span>
      </div>
      {missing > 0 ? <StateNotice role="status" className="mb-3" title={`${missing} ${missing === 1 ? "chart" : "charts"} of this address cannot be shown`}>The series or its candle length is not in the catalogue, it is named twice, or it is beyond the limit of {MAX_PANELS}.</StateNotice> : null}

      {panels.length === 0 ? (
        <div className="ui flex min-h-60 flex-col items-center justify-center gap-1 rounded-lg border border-line bg-surface p-6 text-center">
          <p className="ui m-0 text-base font-medium text-fg">{catalogResult.state !== "AVAILABLE" ? "The list of series could not be read" : addable.length > 0 ? "No chart chosen" : "No price history with candles is stored yet"}</p>
          <p className="ui m-0 max-w-[60ch] text-sm text-fg-muted">
            {catalogResult.state !== "AVAILABLE" ? unreadText(catalogResult) : addable.length > 0 ? "Add the first chart with the button above." : "Charts appear here once a price dataset has been imported and sealed."}
          </p>
        </div>
      ) : (
        <div className="grid items-start gap-4 lg:grid-cols-2">
          {panels.map((panel, index) => {
            const item = catalog.find((entry) => entry.manifest_hash === panel.series)!;
            const rows = rowsFor((hash, timeframes) => {
              const timeframe = hash === panel.series ? panel.timeframe : freeTimeframe(hash, timeframes, panels, panel.timeframe);
              return timeframe && swap(index, { series: hash, timeframe });
            });
            const row = rows.find((entry) => entry.key === panel.series)!;
            const result = candles[index];
            const view = result.state === "AVAILABLE" ? result.value : undefined;
            const name = `${item.instrument ?? row.name}, ${TIMEFRAME_NAME[panel.timeframe].toLowerCase()} candles`;
            const last = view?.candles.at(-1);
            const lastAt = view?.coverage.last_bar_close_at;
            const exact = `${panel.series}.${panel.timeframe}`;
            return (
              <section key={exact} aria-label={name} data-testid="chart-panel" className="ui min-w-0 rounded-lg border border-line bg-surface">
                <div className="flex items-start gap-2 px-3 pt-2.5">
                  <div className="min-w-0 flex-1">
                    <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                      <h2 className="ui m-0 text-base font-semibold text-fg">{item.instrument ?? row.name}</h2>
                      <OriginBadge classification={row.classification} syntheticFlag={row.syntheticFlag} />
                    </div>
                    <p className="ui m-0 mt-0.5 text-xs text-fg-muted">
                      {last ? <>Last recorded close <span className="num font-medium text-fg" title={`Exact: ${last.close}`}>{formatPrice(last.close) ?? last.close}</span>{lastAt ? `, ${ageText(lastAt, ctx.evidenceTime)} ago` : null}</> : "No recorded close"}
                    </p>
                  </div>
                  <Link href={`/chart?series=${panel.series}&tf=${panel.timeframe}`} className={ICON} aria-label={`Open alone: ${name}`} title="Open alone, with indicators and replay"><ArrowUpRight aria-hidden="true" /></Link>
                  {panels.length > 1 ? <Link href={layoutHref(panels.filter((_, i) => i !== index))} className={ICON} aria-label={`Remove: ${name}`} title="Remove from this page"><X aria-hidden="true" /></Link> : null}
                </div>
                <ChartControls rows={rows} selected={row} timeframe={panel.timeframe}
                  timeframes={CHART_TIMEFRAMES.map((id) => ({ id, served: item.timeframes.includes(id) }))}
                  timeframeHref={(id) => swap(index, { series: panel.series, timeframe: id })} />
                {view && view.candles.length > 0 ? (
                  <MarketChart compact drawingSeries={panel.series} stepSeconds={STEP_SECONDS[panel.timeframe]} points={view.candles.map((candle) => ({ ...candle }))}
                    title={`${name}, ${view.candles.length} candles, times in UTC`} />
                ) : (
                  <StateNotice className="m-3" title="This chart cannot be shown">{result.state !== "AVAILABLE" ? unreadText(result) : "No bar of this series may be charted. Open it alone to see the reasons."}</StateNotice>
                )}
              </section>
            );
          })}
        </div>
      )}
    </div>
  );
}

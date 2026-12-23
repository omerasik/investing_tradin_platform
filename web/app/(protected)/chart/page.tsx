import React from "react";
import Link from "next/link";
import {
  CHART_TIMEFRAMES,
  getChartCandles,
  getChartIndicators,
  getChartSeries,
  getChartSeriesCatalog,
  getAllHistoricalDatasets,
  getWorkspaceContext,
  unreadText,
  utc,
  type ChartSeriesRef,
} from "../../lib/data-access";
import { ChartControls } from "../../components/chart/chart-controls";
import { SeriesTable, type SeriesRow } from "../../components/chart/series-table";
import { Facts, OriginBadge, When } from "../../components/browse";
import { ProvenancePanel } from "../../components/provenance-panel";
import { IndicatorEvidence, IndicatorNotices } from "../../components/chart-indicators";
import { parseIndicatorSelection } from "../../lib/chart-indicators";
import { MarketChart, type MarketChartPoint } from "../../components/market-chart";
import { defaultChartSeries } from "../../lib/chart-selection";
import { formatPrice } from "../../lib/format-decimal";
import { buttonClass } from "../../components/ui/button";
import { Panel, StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { ArrowLeft, ArrowRight } from "lucide-react";
import { EVIDENCE_CLASS_BADGE, EVIDENCE_CLASS_LABEL, evidenceClass } from "../../lib/evidence-class";
import { ageText } from "../../lib/terminal-overview";
import { isPhase1BArchiveReplay, isSyntheticTerminalFixture } from "../../dashboard-config";
import { syntheticSeriesPredicate } from "../../lib/series-evidence";
import { researchChart, researchChartHref, strategyLabHref, terminalContext, terminalQuery } from "../terminal/terminal-address";
import { terminalSymbol } from "../terminal/terminal-address";

export const dynamic = "force-dynamic";

export const metadata = { title: "Charts" };

/** The strongest claim each kind of bar supports, in plain words. An unknown ceiling supports none. */
const CEILING_MEANING: Record<string, string> = {
  T0_SYNTHETIC: "Generated bars. They show how the tools work and support no claim about a market.",
  T1_RETROSPECTIVE: "Real values, but when each one became known is not recorded. Use them to describe the past and to check data quality, not to claim that a strategy would have worked.",
  T4_FIRST_PARTY_CAPTURE: "Recorded by our own recorder, with real arrival times. Whether they can support a professional claim is decided for each sealed dataset, not by this chart.",
  NO_TIMING_AUTHORITY: "When these bars were published is not declared, so they cannot show what was known at the moment of a decision (owner decision OR-5).",
};

/** Which kind of data a frame holds, from its published frame kind: never inferred from a label. */
const FRAME_SOURCE: Record<string, string> = {
  T2_ARCHIVE_OHLCV_1M: "Public trade archive",
  OHLCV: "Exchange history, downloaded later",
  T4_OHLCV_1M: "Our own recorder (recorded, not streamed)",
};

function frameSource(item: ChartSeriesRef, synthetic: boolean): string {
  if (synthetic) return "Generated research fixture";
  const source = FRAME_SOURCE[item.frame_kind] ?? "Unrecognised kind of data";
  return item.window ? `${source}, research window` : source;
}

const TIMEFRAME_NAME: Record<string, string> = { "1m": "1-minute", "1h": "1-hour", "4h": "4-hour", "1d": "Daily" };
const CLASS_ORDER: Record<string, number> = { REAL: 0, RECOVERED: 1, UNVERIFIED: 1, CONFLICT: 1, SYNTHETIC: 2 };
const STEP_SECONDS: Record<string, number> = { "1m": 60, "1h": 3_600, "4h": 14_400, "1d": 86_400 };
const DEFAULT_TIMEFRAME = process.env.TRADE_PLATFORM_LITE === "1" ? "1h" : "1d";

export default async function ChartPage({
  searchParams,
}: {
  searchParams?: Promise<{ series?: string; symbol?: string; instrument?: string; tf?: string; end?: string; terminal_context?: string } & Record<string, string | string[] | undefined>>;
}) {
  const params = await searchParams;
  const indicatorSelection = parseIndicatorSelection(params);
  const synthetic = isSyntheticTerminalFixture();
  const replay = isPhase1BArchiveReplay();
  const ctx = await getWorkspaceContext();
  const [catalogResult, datasetsResult] = await Promise.all([
    getChartSeriesCatalog(ctx),
    getAllHistoricalDatasets(ctx),
  ]);
  const catalog = catalogResult.state === "AVAILABLE" ? catalogResult.value.items : [];
  const context = terminalContext(params?.terminal_context);
  const matches = catalog.filter(item => item.manifest_hash === params?.series);
  const association = researchChart(catalogResult.state === "AVAILABLE" ? catalog : undefined, params?.symbol, params?.series);
  // Unmatched dataset -> unverified; the synthetic fixture flag always wins.
  const datasetItems = datasetsResult.state === "AVAILABLE" ? datasetsResult.value.items : [];
  const isSyntheticSeries = syntheticSeriesPredicate(datasetItems, synthetic);
  // UX-1: with no explicit request, a uniquely identified real dataset comes before generated fixtures.
  const preferred = defaultChartSeries(catalog, datasetItems, isSyntheticSeries);
  // An explicit unavailable identity never falls back to another market's first series.
  const selected = params?.symbol !== undefined ? association.series : params?.series !== undefined
    ? matches.length === 1 ? matches[0] : undefined : "series" in preferred ? preferred.series : undefined;
  const selectionReason = params?.symbol !== undefined ? association.reason : params?.series !== undefined && !selected
    ? "Requested chart identity is unavailable or ambiguous in the catalogue."
    : undefined;
  // Why nothing is charted, kept apart: data exists but needs a choice, versus no data at all.
  const emptyState = selected ? null
    : params?.series !== undefined || params?.symbol !== undefined ? "REQUEST_UNAVAILABLE"
    : catalogResult.state !== "AVAILABLE" ? "CATALOGUE_UNAVAILABLE"
    : preferred.kind === "AMBIGUOUS_REAL" ? "SELECTION_NEEDED"
    : catalog.length === 0 ? "NO_DATA" : "NOT_SELECTED";
  const classOf = (item: ChartSeriesRef) => {
    const dataset = datasetItems.find((d) => d.dataset_version_id === item.dataset_version_id);
    return evidenceClass(dataset?.evidence_classification, isSyntheticSeries(item) || dataset?.synthetic_demo === true);
  };
  const selection = params?.terminal_context !== undefined ? context : {...context,
    series: selected?.manifest_hash, symbol: terminalSymbol(selected?.instrument)};
  function chartHref(series: string, timeframe?: string, end?: string): string {
    const item = catalog.find(entry => entry.manifest_hash === series);
    const query = item?.window && terminalSymbol(item.instrument)
      ? new URLSearchParams(researchChartHref(item, selection).split("?")[1])
      : new URLSearchParams({series, terminal_context: terminalQuery(selection).toString()});
    if (timeframe) query.set("tf", timeframe);
    if (end) query.set("end", end);
    for (const [name, value] of indicatorSelection.query) query.append(name, value);
    return `/chart?${query.toString()}`;
  }
  const selectedDataset = selected && datasetsResult.state === "AVAILABLE"
    ? datasetsResult.value.items.find((d) => d.dataset_version_id === selected.dataset_version_id) : undefined;
  const selectedSynthetic = selected ? isSyntheticSeries(selected) : synthetic;
  const selectedClass = evidenceClass(selectedDataset?.evidence_classification, selectedSynthetic || selectedDataset?.synthetic_demo === true);
  const timeframes = selected?.timeframes ?? [];
  const timeframe = timeframes.includes(params?.tf ?? "") ? params!.tf! : timeframes.includes(DEFAULT_TIMEFRAME) ? DEFAULT_TIMEFRAME : timeframes[0];

  const [candlesResult, bucketsResult] = await Promise.all([
    selected && timeframe
      ? getChartCandles(ctx, { manifestHash: selected.manifest_hash, timeframe, end: params?.end })
      : Promise.resolve(undefined),
    // A frame without a declared bar interval keeps the count-bucketed read.
    selected && !timeframe
      ? getChartSeries(ctx, { manifestHash: selected.manifest_hash, instrument: params?.instrument })
      : Promise.resolve(undefined),
  ]);
  const candles = candlesResult?.state === "AVAILABLE" ? candlesResult.value : undefined;
  const buckets = bucketsResult?.state === "AVAILABLE" ? bucketsResult.value : undefined;
  const seriesResult = candlesResult ?? bucketsResult;
  // Read after the candles so the request and its check use exactly the candles on screen.
  const indicatorsResult = candles && candles.candles.length > 0 && indicatorSelection.specs.length > 0
    ? await getChartIndicators(ctx, candles, indicatorSelection.specs) : undefined;
  const indicators = indicatorsResult?.state === "AVAILABLE" ? indicatorsResult.value : undefined;

  const points: MarketChartPoint[] = candles
    ? candles.candles.map((c) => ({ ...c }))
    : (buckets?.buckets ?? []).map((b) => ({
      open_at: b.first_bar_at, close_at: null, open: b.open, high: b.high, low: b.low, close: b.close,
      volume: b.volume, bar_count: b.bar_count, expected_bar_count: null, complete: null,
    }));
  const instrument = candles?.series.instrument ?? buckets?.instrument ?? selected?.instrument ?? "Bars";
  // Candles know when their last source bar closed; count buckets only know when it opened.
  const lastBar = candles
    ? { at: candles.coverage.last_bar_close_at, verb: "closed" }
    : { at: buckets?.buckets.at(-1)?.last_bar_at ?? null, verb: "opened" };
  // Only the newest page of candles ends with the series' last recorded close.
  const lastClose = candles?.end ? null : points.at(-1)?.close ?? null;
  const seriesName = (item: ChartSeriesRef) => isSyntheticSeries(item) && item.window
    ? `${item.instrument} ${item.window.first_utc_day} to ${item.window.last_utc_day}` : item.label;
  const rows: SeriesRow[] = catalog.map((item) => {
    const dataset = datasetItems.find((d) => d.dataset_version_id === item.dataset_version_id);
    const lastBarAt = item.window?.last_bar_close_at ?? null;
    return {
      key: item.manifest_hash, href: chartHref(item.manifest_hash), name: seriesName(item),
      source: `${item.instrument ? `${item.instrument}. ` : ""}${frameSource(item, isSyntheticSeries(item))}`,
      classification: dataset?.evidence_classification ?? null, syntheticFlag: isSyntheticSeries(item) || dataset?.synthetic_demo === true,
      lastBarAt, age: lastBarAt ? ageText(lastBarAt, ctx.evidenceTime) : null, timeframes: item.timeframes, ceiling: item.tier_ceiling,
      order: CLASS_ORDER[classOf(item)],
    };
  }).sort((a, b) => a.order - b.order);
  const candleName = timeframe ? `${TIMEFRAME_NAME[timeframe] ?? timeframe} candles` : "Grouped bars";

  return (
    <div className="workspace-container">
      <header className="ui mb-4 flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
            <h1 className="ui m-0 text-xl font-semibold tracking-[-0.01em] text-fg">{selected ? instrument : "Charts"}</h1>
            {selected ? <OriginBadge classification={selectedDataset?.evidence_classification} syntheticFlag={selectedSynthetic || selectedDataset?.synthetic_demo === true} /> : null}
          </div>
          <p className="ui m-0 mt-1 text-sm text-fg-muted">
            {!selected ? "Recorded price history. Never live prices."
              : lastBar.at ? <>{candleName}. Last bar {lastBar.verb} <When value={lastBar.at} />, {ageText(lastBar.at, ctx.evidenceTime)} ago. Not a live price.</>
                : `${candleName}. Not live prices.`}
          </p>
        </div>
        {selected && lastClose ? (
          <div className="text-left sm:text-right">
            <div className="num text-2xl font-semibold leading-tight text-fg" title={`Exact: ${lastClose}`}>{formatPrice(lastClose) ?? lastClose}</div>
            <div className="text-xs text-fg-subtle">Last recorded close</div>
          </div>
        ) : null}
      </header>

      <article aria-label="Market Chart" className="ui grid min-w-0 gap-4">
        <div className="ui min-w-0 rounded-lg border border-line bg-surface">
          <ChartControls
            rows={rows} selected={rows.find((row) => row.key === selected?.manifest_hash)}
            timeframes={CHART_TIMEFRAMES.map((id) => ({ id, served: timeframes.includes(id) }))} timeframe={timeframe}
            timeframeHref={(id) => chartHref(selected!.manifest_hash, id)}
            indicators={selected && timeframe ? { href: chartHref(selected.manifest_hash, timeframe, params?.end), selection: indicatorSelection } : undefined}
          />
          {selectionReason ? <StateNotice role="status" className="m-3" title={selectionReason}>Choose a series from the list below.</StateNotice> : null}
          {!synthetic && !params?.series && !params?.symbol && preferred.kind === "SYNTHETIC_ONLY" ? (
            <StateNotice tone="warning" role="note" className="m-3" title="This series is generated, not market data">
              No real price history is stored yet. It is shown first as soon as a sealed real dataset exists.
            </StateNotice>
          ) : null}
          <IndicatorNotices result={indicatorsResult} notices={selected && !timeframe && indicatorSelection.selected.length > 0
            ? ["Indicators are not available: this series declares no bar length, so a missing bar could not be detected."] : indicatorSelection.notices} />

          {selected && (candles ?? buckets) && points.length > 0 ? (
            <>
              <MarketChart
                key={`${selected.manifest_hash}-${timeframe ?? "grouped"}-${params?.instrument ?? ""}-${params?.end ?? ""}`}
                replayable
                points={points}
                indicators={indicators?.indicators}
                stepSeconds={timeframe ? STEP_SECONDS[timeframe] : null}
                title={`${instrument} ${timeframe ?? "bucketed"} candlestick chart, ${selectedSynthetic ? "synthetic fixture" : selected.label}, ${points.length} candles, times in UTC`}
              />
              {candles && (candles.earlier_end || candles.end) ? (
                <nav aria-label="Chart history" className="flex flex-wrap gap-2 border-t border-line-subtle px-3 py-2">
                  {candles.earlier_end ? (
                    <Link href={chartHref(selected.manifest_hash, timeframe, candles.earlier_end)} className={buttonClass()}>
                      <ArrowLeft aria-hidden="true" className="size-3.5" />Earlier candles
                    </Link>
                  ) : null}
                  {candles.end ? (
                    <Link href={chartHref(selected.manifest_hash, timeframe)} className={buttonClass()}>
                      Latest candles<ArrowRight aria-hidden="true" className="size-3.5" />
                    </Link>
                  ) : null}
                </nav>
              ) : null}
            </>
          ) : selected ? (
            <StateNotice className="m-3" title="This series cannot be charted">
              {seriesResult && seriesResult.state !== "AVAILABLE" ? unreadText(seriesResult)
                : (candles ?? buckets)?.state === "UNAVAILABLE" ? "No bar of this series may be charted. The reasons are listed under the data details below."
                  : "The bars could not be read."}
            </StateNotice>
          ) : emptyState === "SELECTION_NEEDED" && preferred.kind === "AMBIGUOUS_REAL" ? (
            <section aria-label="Choose a series" data-selection-state="SELECTION_NEEDED" className="ui p-4">
              <h2 className="ui m-0 text-base font-semibold text-fg">Choose a series to chart</h2>
              <p className="ui m-0 mt-1 text-sm text-fg-muted">
                Data is available: {preferred.candidates.length} verified real datasets are catalogued; the chart does not choose between them for you.
              </p>
              <ul className="ui m-0 mt-3 grid list-none gap-2 p-0 sm:grid-cols-2">
                {preferred.candidates.map((item) => (
                  <li key={item.manifest_hash}>
                    <Link href={chartHref(item.manifest_hash)} className="ui flex flex-col rounded-md border border-line px-3 py-2 text-sm no-underline hover:border-accent">
                      <span className="font-medium text-fg">{item.label}</span>
                      <span className="text-xs text-fg-subtle">{item.instrument ?? "Instrument not declared"}. {frameSource(item, isSyntheticSeries(item))}.</span>
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ) : (
            <div data-selection-state={emptyState ?? undefined} className="ui flex min-h-60 flex-col items-center justify-center gap-1 p-6 text-center">
              <p className="ui m-0 text-base font-medium text-fg">
                {emptyState === "NO_DATA" ? "No price history is stored yet"
                  : emptyState === "CATALOGUE_UNAVAILABLE" ? "The list of series could not be read"
                  : emptyState === "REQUEST_UNAVAILABLE" ? "The requested series is not charted" : "No series selected"}
              </p>
              <p className="ui m-0 max-w-[60ch] text-sm text-fg-muted">
                {emptyState === "NO_DATA" ? "A chart appears here once a price dataset has been imported and sealed. Nothing is shown in its place."
                  : emptyState === "CATALOGUE_UNAVAILABLE" ? unreadText(catalogResult) : "Pick a series from the menu above or the list below."}
              </p>
            </div>
          )}
          {selected && !timeframe ? (
            <p className="ui m-0 border-t border-line-subtle px-3 py-2 text-sm text-fg-muted">
              This series declares no bar length, so consecutive bars are grouped{buckets ? ` (${buckets.bars_per_bucket.toLocaleString("en-US")} bars per point)` : ""} and no timeframe can be chosen.
            </p>
          ) : null}
          {selected && buckets && buckets.instruments.length > 1 ? (
            <ul className="ui m-0 flex list-none flex-wrap gap-2 border-t border-line-subtle px-3 py-2" aria-label="Instruments in this series">
              {buckets.instruments.map((name) => (
                <li key={name}>
                  <Link href={`/chart?series=${selected.manifest_hash}&instrument=${encodeURIComponent(name)}`} aria-current={name === buckets.instrument ? "page" : undefined}
                    className={buttonClass({ className: name === buckets.instrument ? "border-accent bg-accent-soft" : undefined })}>{name}</Link>
                </li>
              ))}
            </ul>
          ) : null}
        </div>

        {indicators ? <IndicatorEvidence view={indicators} synthetic={selectedSynthetic} evidenceLabel={EVIDENCE_CLASS_LABEL[selectedClass]} /> : null}

        {selected ? (
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <Panel title="What this data is">
              <div className="grid gap-3 text-sm text-fg-muted">
                <p
                  className="ui m-0"
                  role="note"
                  aria-label="Dataset evidence class"
                  data-evidence-class={selectedClass}
                  data-series-synthetic={String(selectedSynthetic)}
                  data-manifest-hash={selected.manifest_hash}
                  data-dataset-version-id={selected.dataset_version_id}
                  data-dataset-version={selectedDataset?.version ?? ""}
                >
                  <span className={EVIDENCE_CLASS_BADGE[selectedClass]}>{EVIDENCE_CLASS_LABEL[selectedClass]}</span>
                  {selectedDataset ? null : " No sealed dataset record matches this series."}
                  <span className="mt-2 block">
                    <span data-frame-source={selected.frame_kind}>{frameSource(selected, selectedSynthetic)}</span>.{" "}
                    {selected.window ? <>Coverage is limited to {selected.window.first_utc_day} to {selected.window.last_utc_day}.</> : "Coverage is limited to the catalogued frame."} Nothing outside it is shown.
                  </span>
                </p>
                <p className="ui m-0" role="note">
                  <strong className={selectedSynthetic ? "text-xs font-semibold text-warning-fg" : "text-xs font-semibold text-fg"}>
                    {selectedSynthetic ? "SYNTHETIC RESEARCH BARS" : "HISTORICAL RESEARCH BARS: NOT LIVE PRICES."}
                  </strong>{" "}
                  <span className="block">The chart never updates on its own.</span>
                </p>
                <p className="ui m-0">
                  <span className="block">{replay && selected.window && selected.tier_ceiling === "NO_TIMING_AUTHORITY"
                    ? "Publication lag is unknown. These event-time bars cannot establish when a decision could have used the data."
                    : CEILING_MEANING[selected.tier_ceiling] ?? "Unrecognised ceiling: treat the bars as having no timing authority."}</span>
                  <code className="mt-1 block text-xs text-fg-subtle">CLAIM CEILING: {selected.tier_ceiling}</code>
                </p>
                <ul className="ui m-0 flex list-none flex-wrap gap-x-4 gap-y-1 p-0" aria-label="Related research">
                  {selected.window && selected.instrument ? (
                    <li><Link href={strategyLabHref(selection.paperStudy, selection.paperTrial, selection)}>Strategy Lab studies on {selected.instrument}</Link></li>
                  ) : null}
                  <li><Link href={`/terminal?${terminalQuery(selection)}`}>Candidate review</Link></li>
                </ul>
              </div>
            </Panel>

            <Panel title="How complete it is">
              {candles ? (
                <>
                  <Facts items={[
                    { label: "First bar (UTC)", value: <When value={candles.coverage.first_bar_at} /> },
                    { label: "Last bar closed (UTC)", value: <When value={candles.coverage.last_bar_close_at} /> },
                    { label: "One-minute bars", value: candles.coverage.source_bars.toLocaleString("en-US") },
                    { label: "Minutes without a bar", value: `${candles.coverage.missing_source_bars.toLocaleString("en-US")} of ${candles.coverage.expected_source_bars.toLocaleString("en-US")}` },
                    { label: "Candles in this view", value: candles.candles.length.toLocaleString("en-US") },
                    { label: "Partial candles in this view", value: candles.partial_candles.toLocaleString("en-US") },
                  ]} />
                  {candles.coverage.holdout_boundary ? (
                    <p className="ui m-0 mt-3 text-sm text-fg-muted">Bars from {candles.coverage.holdout_boundary.slice(0, 10)} on are held out for a final test and are never read here.</p>
                  ) : null}
                  {candles.gaps.length > 0 || candles.partial_candles > 0 ? (
                    <TechnicalDetails className="mt-3" summary={`Gaps (${candles.gaps.length.toLocaleString("en-US")}) and partial candles (${candles.partial_candles.toLocaleString("en-US")})`}>
                      <ul className="ui m-0 grid max-h-60 list-disc gap-1 overflow-y-auto pl-4" tabIndex={0} aria-label="Gaps and partial candles">
                        {candles.gaps.map((gap) => (
                          <li key={gap.after_open_at}>
                            Gap: {gap.missing_candles.toLocaleString("en-US")} {timeframe} candle(s) without data between {utc(gap.after_open_at)} and {utc(gap.before_open_at)}. Left empty, not filled.
                          </li>
                        ))}
                        {candles.candles.filter((c) => !c.complete).map((c) => (
                          <li key={c.open_at}>Partial: {utc(c.open_at)} is built from {c.bar_count} of {c.expected_bar_count} one-minute bars.</li>
                        ))}
                      </ul>
                    </TechnicalDetails>
                  ) : null}
                </>
              ) : buckets ? (
                <Facts items={[
                  { label: "Bars for this instrument", value: buckets.bars_in_frame_for_instrument.toLocaleString("en-US") },
                  { label: "Bars per point", value: buckets.bars_per_bucket.toLocaleString("en-US") },
                  { label: "Last bar opened (UTC)", value: <When value={buckets.buckets.at(-1)?.last_bar_at} missing="Not stated" /> },
                ]} />
              ) : <p className="ui m-0 text-sm text-fg-muted">Not known, because the bars could not be read.</p>}
              <ProvenancePanel
                  source={selectedSynthetic ? "instrument_chart_v1: generated synthetic fixture" : selected.window
                    ? `instrument_chart_v1: T2 research window ${selected.window.first_utc_day}..${selected.window.last_utc_day} (Bybit public trade archive, ${selected.window.files} daily files)`
                    : `instrument_chart_v1: ${selected.frame_kind} frame`}
                  recordId={selected.dataset_version_id}
                  datasetVersion={selected.window ? `window identity ${selected.window.content_hash}` : undefined}
                  contentHash={selected.manifest_hash}
                  version={(candles ?? buckets)?.version ?? "instrument-chart-v1"}
                  asOf={ctx.evidenceTime}
                  limitations={[
                    ...(selected.window
                      ? [
                        `Not-published days: ${selected.window.not_published_days.length ? selected.window.not_published_days.join(", ") : "none"}; rejected days: ${selected.window.rejected_days.length ? selected.window.rejected_days.join(", ") : "none"}; day gaps: ${selected.window.day_gaps.length}.`,
                        `Bar frame logical content hash ${selected.window.bar_logical_content_hash}.`,
                      ]
                      : []),
                    ...((candles ?? buckets)?.limitations ?? []),
                  ]}
              />
            </Panel>
          </div>
        ) : null}
      </article>

      <Panel as="article" title="All series" description="Every price series the chart can show. Real market history comes first." aria-label="Chart Series" className="mt-4" bodyClassName={rows.length > 0 ? "p-0" : undefined}>
        {rows.length > 0 ? <SeriesTable rows={rows} selectedKey={selected?.manifest_hash} /> : (
          <p className="ui m-0 text-sm text-fg-muted">{catalogResult.state === "AVAILABLE" ? "No chartable bar frame is catalogued." : unreadText(catalogResult)}</p>
        )}
      </Panel>
    </div>
  );
}

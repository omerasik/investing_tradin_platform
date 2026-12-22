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
  stateText,
  utc,
  type ChartSeriesRef,
} from "../../lib/data-access";
import { EvidenceReviewLinks } from "../../components/evidence-review-links";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { QualityStateBadge } from "../../components/quality-state-badge";
import { KeyValueGrid } from "../../components/key-value-grid";
import { ProvenancePanel } from "../../components/provenance-panel";
import { IndicatorEvidence, IndicatorForm, IndicatorNotices } from "../../components/chart-indicators";
import { parseIndicatorSelection } from "../../lib/chart-indicators";
import { MarketChart, type MarketChartPoint } from "../../components/market-chart";
import { defaultChartSeries } from "../../lib/chart-selection";
import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/badge";
import { ChevronDown, Clock, Database, FlaskConical, Info, ListChecks, TriangleAlert } from "lucide-react";
import { EVIDENCE_CLASS_BADGE, EVIDENCE_CLASS_LABEL, evidenceClass } from "../../lib/evidence-class";
import { MarketOverview } from "../../components/market-overview";
import { ageText, overviewRows } from "../../lib/terminal-overview";
import { decimalText } from "../../lib/decimal-text";
import { ResearchWorkflowNav } from "../../components/research-workflow-nav";
import { isPhase1BArchiveReplay, isSyntheticTerminalFixture } from "../../dashboard-config";
import { syntheticSeriesPredicate } from "../../lib/series-evidence";
import { researchChart, researchChartHref, strategyLabHref, terminalContext, terminalQuery } from "../terminal/compare-section";
import { terminalSymbol } from "../terminal/symbol-navigation";

export const dynamic = "force-dynamic";

const CEILING_MEANING: Record<string, string> = {
  T1_RETROSPECTIVE: "Real values with no defensible historical knowledge time: descriptive and data-quality research only, never a performance claim.",
  T4_FIRST_PARTY_CAPTURE: "Our own recorder's arrival times. Professional eligibility is still decided per sealed dataset, not by this chart.",
  NO_TIMING_AUTHORITY: "No timing contract: T2 event-time bars stay unconditional until a publication lag is declared (owner decision OR-5).",
};

/** Which kind of data a frame holds, from its published frame kind: never inferred from a label. */
const FRAME_SOURCE: Record<string, string> = {
  T2_ARCHIVE_OHLCV_1M: "HISTORICAL · T2 public trade archive",
  OHLCV: "HISTORICAL · T1 REST composite (retrospective)",
  T4_OHLCV_1M: "FORWARD CAPTURE · T4 first-party recorder (recorded, not streamed)",
};

function frameSource(item: ChartSeriesRef, synthetic: boolean): string {
  if (synthetic) return "SYNTHETIC · generated research fixture";
  const source = FRAME_SOURCE[item.frame_kind] ?? "UNRECOGNISED frame kind";
  return item.window ? `${source} (catalogued research window)` : source;
}

/** The terminal's research universe; a symbol without a catalogued window is shown as unavailable. */
const UNIVERSE = ["BTCUSDT", "ETHUSDT", "SOLUSDT"] as const;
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
  const windowFor = (symbol: string): ChartSeriesRef | undefined => researchChart(catalog, symbol).series;
  const groups: Array<{ key: string; title: string; note: string; items: ChartSeriesRef[] }> = [
    { key: "real", title: "Real market history", note: "Sealed datasets with verified real provenance", items: catalog.filter((item) => classOf(item) === "REAL") },
    { key: "other", title: "Other historical series", note: "Not synthetic, provenance not verified as real", items: catalog.filter((item) => !["REAL", "SYNTHETIC"].includes(classOf(item))) },
    { key: "synthetic", title: "Synthetic research fixtures", note: "Generated for testing the research workflow, not market data", items: catalog.filter((item) => classOf(item) === "SYNTHETIC") },
  ];
  const seriesName = (item: ChartSeriesRef) => isSyntheticSeries(item) && item.window
    ? `${item.instrument} ${item.window.first_utc_day}..${item.window.last_utc_day} (1m bars)` : item.label;
  const selectedTone = selectedClass === "REAL" ? "text-positive-fg" : selectedClass === "SYNTHETIC" ? "text-warning-fg" : "text-fg-muted";

  return (
    <div className="workspace-container ui flex flex-col">
      <WorkspaceToolbar
        title="Market Chart"
        subtitle={synthetic && catalog.every(isSyntheticSeries) ? "Generated research bars from one exact catalogued fixture. No market prices."
          : "Historical research bars from one exact catalogued frame, with the claim those bars can support. Never live prices."}
        // Page state only: authority states are unchanged. Several verified real datasets need the
        // operator's choice, which is not the same as nothing being available.
        status={selected ? "AVAILABLE" : emptyState === "SELECTION_NEEDED" ? "SELECTION_REQUIRED"
          : catalogResult.state === "AVAILABLE" ? "UNAVAILABLE" : catalogResult.state}
        statusLabel={selected ? "Series available" : emptyState === "SELECTION_NEEDED" ? "SELECTION REQUIRED" : undefined}
        meta={selected ? <Badge mono title="The strongest claim these bars can support">CLAIM CEILING: {selected.tier_ceiling}</Badge> : undefined}
        asOf={ctx.evidenceTime}
      />

      <ResearchWorkflowNav current="chart" hrefs={{terminal: `/terminal?${terminalQuery(selection)}`,
        chart: selected ? chartHref(selected.manifest_hash, timeframe, params?.end) : null,
        "strategy-lab": strategyLabHref(selection.paperStudy, selection.paperTrial, selection),
        validation: `/terminal?${terminalQuery(selection)}#validation`}}
        notes={emptyState === "SELECTION_NEEDED" ? {chart: "Choose a dataset below"} : undefined} />

      <article className="ui mb-4 min-w-0 overflow-hidden rounded-lg border border-line bg-surface" aria-label="Market Chart">
        {/* Toolbar: what is charted, and the controls that change it. */}
        <div className="flex flex-wrap items-center gap-x-4 gap-y-2 border-b border-line-subtle px-3 py-2">
          <h2 className="ui m-0 flex min-w-0 items-baseline gap-2 text-base font-semibold text-fg">
            <span className="num">{instrument}</span>
            {timeframe ? <span className="text-xs font-medium text-fg-subtle">{timeframe}</span> : null}
            <span className="sr-only">
              <QualityStateBadge
                status={selected ? (candles ?? buckets)?.state ?? seriesResult?.state : catalogResult.state}
                label={selected ? `CLAIM CEILING: ${selected.tier_ceiling}` : undefined}
              />
            </span>
          </h2>

          <nav aria-label="Instrument">
            <ul className="m-0 flex list-none flex-wrap items-center gap-1 p-0">
              {UNIVERSE.map((symbol) => {
                const item = windowFor(symbol);
                return (
                  <li key={symbol}>
                    {item ? (
                      <Link href={chartHref(item.manifest_hash, timeframe)} aria-current={item.manifest_hash === selected?.manifest_hash ? "page" : undefined}
                        className={cn("inline-flex h-7 items-center rounded-md border px-2.5 text-xs font-semibold no-underline",
                          item.manifest_hash === selected?.manifest_hash ? "border-accent/50 bg-accent-soft text-fg" : "border-line text-fg-muted hover:border-line-strong hover:text-fg")}>
                        {symbol}
                      </Link>
                    ) : (
                      <span className="chart-option-unavailable inline-flex h-7 items-center rounded-md border border-dashed border-line px-2.5 text-xs text-fg-subtle"
                        title="No unique catalogued T2 research window">
                        {symbol}<span className="sr-only">: UNAVAILABLE (no unique catalogued T2 research window)</span>
                      </span>
                    )}
                  </li>
                );
              })}
            </ul>
          </nav>

          {selected && (
            <nav aria-label="Timeframe">
              <ul className="m-0 flex list-none items-center gap-px overflow-hidden rounded-md border border-line bg-line p-0">
                {CHART_TIMEFRAMES.map((tf) => (
                  <li key={tf}>
                    {timeframes.includes(tf) ? (
                      <Link href={chartHref(selected.manifest_hash, tf)} aria-current={tf === timeframe ? "page" : undefined}
                        className={cn("inline-flex h-7 min-w-9 items-center justify-center px-2 text-xs font-medium no-underline",
                          tf === timeframe ? "bg-accent-soft text-fg" : "bg-surface text-fg-muted hover:text-fg")}>
                        {tf}
                      </Link>
                    ) : (
                      <span className="chart-option-unavailable inline-flex h-7 min-w-9 items-center justify-center bg-surface px-2 text-xs text-fg-subtle line-through decoration-fg-subtle/60"
                        title={`${tf} is not served for this frame`}>
                        {tf}<span className="sr-only">: UNAVAILABLE</span>
                      </span>
                    )}
                  </li>
                ))}
              </ul>
            </nav>
          )}

          {catalog.length > 0 && (
            <details className="disclosure relative ml-auto">
              <summary className="inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-md border border-line px-2.5 text-xs font-medium text-fg-muted hover:border-line-strong hover:text-fg">
                <Database aria-hidden="true" className="size-3.5" />
                <span className="max-w-[16rem] truncate">{selected ? seriesName(selected) : "Choose a dataset"}</span>
                <ChevronDown aria-hidden="true" className="chev size-3.5" />
              </summary>
              <div className="absolute right-0 z-20 mt-1 w-[min(420px,calc(100vw-32px))] rounded-lg border border-line bg-surface p-1.5 shadow-pop">
                {groups.filter((group) => group.items.length).map((group) => (
                  <div key={group.key} className="mb-1">
                    <div className="px-2 pb-0.5 pt-1.5 text-2xs font-semibold uppercase tracking-wider text-fg-subtle">{group.title}</div>
                    <ul className="m-0 list-none p-0">
                      {group.items.map((item) => (
                        <li key={item.manifest_hash}>
                          <Link href={chartHref(item.manifest_hash)} aria-current={item.manifest_hash === selected?.manifest_hash ? "true" : undefined}
                            className={cn("block rounded-md px-2 py-1.5 text-xs no-underline hover:bg-surface-2",
                              item.manifest_hash === selected?.manifest_hash ? "bg-accent-soft text-fg" : "text-fg-muted")}>
                            <span className="block truncate font-medium text-fg">{seriesName(item)}</span>
                            <span className="block truncate text-2xs text-fg-subtle">{frameSource(item, isSyntheticSeries(item))} · {item.tier_ceiling}</span>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
              </div>
            </details>
          )}
        </div>

        {selected && timeframe ? <IndicatorForm href={chartHref(selected.manifest_hash, timeframe, params?.end)} selection={indicatorSelection} /> : null}

        <div className="grid min-w-0 xl:grid-cols-[minmax(0,1fr)_300px]">
          <div className="min-w-0 p-3">
            {selectionReason ? (
              <p className="empty-notice ui mb-3 flex items-start gap-2 rounded-md border border-line bg-surface-inset px-3 py-2 text-xs text-fg-muted" role="status">
                <Info aria-hidden="true" className="mt-0.5 size-3.5 shrink-0" />
                <span>{selectionReason} Choose an exact catalogued window below.</span>
              </p>
            ) : null}
            {!params?.series && !params?.symbol && preferred.kind === "SYNTHETIC_ONLY" ? (
              <p className="ui mb-3 flex items-start gap-2 rounded-md border border-warning/35 bg-warning-soft px-3 py-2 text-xs text-fg-muted" role="note">
                <FlaskConical aria-hidden="true" className="mt-0.5 size-3.5 shrink-0 text-warning-fg" />
                <span>Only synthetic research fixtures are catalogued here, so the default chart is a generated fixture. Real market history appears first once a sealed real dataset is published.</span>
              </p>
            ) : null}

            <IndicatorNotices result={indicatorsResult} notices={selected && !timeframe && indicatorSelection.selected.length > 0
              ? ["Indicators UNAVAILABLE: this frame declares no bar interval, so a missing bar could not be detected."] : indicatorSelection.notices} />
            {selected && (candles ?? buckets) && points.length > 0 ? (
              <>
                <MarketChart
                  points={points}
                  indicators={indicators?.indicators}
                  stepSeconds={timeframe ? STEP_SECONDS[timeframe] : null}
                  title={`${instrument} ${timeframe ?? "bucketed"} candlestick chart, ${selectedSynthetic ? "synthetic fixture" : selected.label}, ${points.length} candles, times in UTC`}
                />
                {candles && (
                  <nav aria-label="Chart history" className="chart-paging mt-2 flex flex-wrap gap-4 text-xs">
                    {candles.earlier_end
                      ? <Link href={chartHref(selected.manifest_hash, timeframe, candles.earlier_end)}>Earlier candles (before {utc(candles.earlier_end)})</Link>
                      : <span className="text-fg-subtle">Earliest candle of the series is shown</span>}
                    {candles.end && <Link href={chartHref(selected.manifest_hash, timeframe)}>Latest candles</Link>}
                  </nav>
                )}
              </>
            ) : selected ? (
              <p className="empty-notice ui flex min-h-60 items-center justify-center rounded-md border border-dashed border-line bg-surface-inset p-6 text-center text-xs text-fg-muted">
                {seriesResult && seriesResult.state !== "AVAILABLE"
                  ? stateText(seriesResult)
                  : (candles ?? buckets)?.state === "UNAVAILABLE"
                    ? "UNAVAILABLE: no bar of this frame may be charted (see limitations below)."
                    : "UNAVAILABLE"}
              </p>
            ) : emptyState === "SELECTION_NEEDED" && preferred.kind === "AMBIGUOUS_REAL" ? (
              <section aria-label="Choose a dataset" data-selection-state="SELECTION_NEEDED"
                className="ui rounded-md border border-accent/35 bg-accent-soft p-4">
                <h3 className="ui m-0 flex items-center gap-2 text-sm font-semibold text-fg">
                  <ListChecks aria-hidden="true" className="size-4 text-accent-fg" />Choose a dataset to chart
                </h3>
                <p className="ui m-0 mt-1 text-xs text-fg-muted">
                  Data is available: {preferred.candidates.length} verified real datasets are catalogued; the chart does not choose between them for you.
                </p>
                <ul className="ui m-0 mt-3 grid list-none gap-1.5 p-0 sm:grid-cols-2">
                  {preferred.candidates.map((item) => (
                    <li key={item.manifest_hash}>
                      <Link href={chartHref(item.manifest_hash)}
                        className="ui flex flex-col rounded-md border border-line bg-surface px-3 py-2 text-xs hover:border-accent">
                        <span className="font-semibold text-fg">{item.instrument ?? "Instrument not declared"} &middot; {item.label}</span>
                        <span className="text-2xs text-fg-subtle">{frameSource(item, isSyntheticSeries(item))} &middot; CLAIM CEILING: {item.tier_ceiling}</span>
                      </Link>
                    </li>
                  ))}
                </ul>
              </section>
            ) : (
              <div data-selection-state={emptyState ?? undefined}
                className="ui flex min-h-60 flex-col items-center justify-center gap-1 rounded-md border border-dashed border-line bg-surface-inset p-6 text-center">
                <Database aria-hidden="true" className="size-5 text-fg-subtle" />
                <p className="ui m-0 text-sm font-medium text-fg">
                  {emptyState === "NO_DATA" ? "No data: nothing chartable is catalogued"
                    : emptyState === "CATALOGUE_UNAVAILABLE" ? "No data: the series catalogue is unavailable"
                    : emptyState === "REQUEST_UNAVAILABLE" ? "The requested series is not charted"
                    : "No series selected"}
                </p>
                <p className="ui m-0 text-xs text-fg-subtle">
                  {emptyState === "NO_DATA" ? "No chartable bar frame is catalogued. Nothing is shown in its place."
                    : emptyState === "CATALOGUE_UNAVAILABLE" ? stateText(catalogResult)
                    : "Pick a dataset from the list below or the dataset menu above."}
                </p>
              </div>
            )}

            {selected && !timeframe && (
              <p className="empty-notice ui mt-3 text-xs text-fg-muted">
                Timeframes UNAVAILABLE: this frame declares no bar interval, so it is shown as consecutive-bar buckets
                {buckets ? ` (${buckets.bars_per_bucket.toLocaleString("en-US")} bars per point)` : ""}.
              </p>
            )}
            {selected && buckets && buckets.instruments.length > 1 && (
              <ul className="chart-series-list mt-3" aria-label="Instruments in frame">
                {buckets.instruments.map((name) => (
                  <li key={name}>
                    <Link
                      href={`/chart?series=${selected.manifest_hash}&instrument=${encodeURIComponent(name)}`}
                      aria-current={name === buckets.instrument ? "page" : undefined}
                    >
                      {name}
                    </Link>
                  </li>
                ))}
              </ul>
            )}

            {indicators && <IndicatorEvidence view={indicators} synthetic={selectedSynthetic} evidenceLabel={EVIDENCE_CLASS_LABEL[selectedClass]} />}
            {candles && (
              <KeyValueGrid
                columns={4}
                items={[
                  { key: "first", label: "First Bar (UTC)", value: utc(candles.coverage.first_bar_at) },
                  { key: "last", label: "Last Bar Close (UTC)", value: utc(candles.coverage.last_bar_close_at) },
                  { key: "source", label: "1m Source Bars", value: candles.coverage.source_bars.toLocaleString("en-US") },
                  {
                    key: "missing", label: "Minutes Without a Bar",
                    value: `${candles.coverage.missing_source_bars.toLocaleString("en-US")} of ${candles.coverage.expected_source_bars.toLocaleString("en-US")}`,
                  },
                  { key: "shown", label: "Candles Shown", value: candles.candles.length.toLocaleString("en-US") },
                  { key: "partial", label: "Partial Candles Shown", value: candles.partial_candles.toLocaleString("en-US") },
                  { key: "gaps", label: "Gaps Shown", value: candles.gaps.length.toLocaleString("en-US") },
                  {
                    key: "holdout", label: "Holdout Excluded",
                    value: candles.coverage.holdout_boundary
                      ? `Every bar on/after ${candles.coverage.holdout_boundary.slice(0, 10)} (never read)`
                      : "Not applicable (not T2 research bars)",
                  },
                ]}
              />
            )}
            {buckets && (
              <KeyValueGrid
                columns={4}
                items={[
                  { key: "bars", label: "Bars in Frame", value: buckets.bars_in_frame_for_instrument.toLocaleString("en-US") },
                  { key: "bucket", label: "Bars per Point", value: buckets.bars_per_bucket.toLocaleString("en-US") },
                  { key: "last", label: "Last Close", value: buckets.buckets.at(-1) ? decimalText(buckets.buckets.at(-1)!.close) : "UNAVAILABLE" },
                  { key: "last_at", label: "Last Bar (UTC)", value: utc(buckets.buckets.at(-1)?.last_bar_at) },
                ]}
              />
            )}

            {candles && (candles.gaps.length > 0 || candles.partial_candles > 0) && (
              <details className="chart-gap-list disclosure ui rounded-md border border-line-subtle bg-surface-inset text-xs">
                <summary className="px-3 py-2 font-medium text-fg-muted">Missing periods and partial candles in this view</summary>
                <ul className="border-t border-line-subtle px-3 py-2 pl-7">
                  {candles.gaps.map((gap) => (
                    <li key={gap.after_open_at}>
                      GAP: {gap.missing_candles.toLocaleString("en-US")} {timeframe} candle(s) with no source bar between {utc(gap.after_open_at)} and {utc(gap.before_open_at)}; not filled.
                    </li>
                  ))}
                  {candles.candles.filter((c) => !c.complete).map((c) => (
                    <li key={c.open_at}>
                      PARTIAL: {utc(c.open_at)} built from {c.bar_count} of {c.expected_bar_count} one-minute bars.
                    </li>
                  ))}
                </ul>
              </details>
            )}
          </div>

          {/* Inspector: what these bars are and what they can support. */}
          {selected && (
            <aside aria-label="Series details" className="min-w-0 border-t border-line-subtle bg-surface-inset/40 p-3 text-xs xl:border-l xl:border-t-0">
              <div className="space-y-3">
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
                  <span className="mb-1 block text-2xs font-semibold uppercase tracking-wider text-fg-subtle">Evidence class</span>
                  <span className={EVIDENCE_CLASS_BADGE[selectedClass]}>{EVIDENCE_CLASS_LABEL[selectedClass]}</span>
                  {selectedDataset ? null : " (no sealed dataset record matched this series)"}
                  <span className="mt-1.5 block text-fg-muted">Coverage limited to {selected.window ? `${selected.window.first_utc_day}..${selected.window.last_utc_day}` : "the catalogued frame"}; nothing outside it is shown.</span>
                </p>

                <div className={cn("chart-historical-notice ui m-0 rounded-md border px-2.5 py-2",
                  selectedSynthetic ? "border-warning/35 bg-warning-soft" : "border-line bg-surface")} role="note">
                  <strong className={cn("flex items-center gap-1.5 text-2xs font-semibold tracking-wide", selectedSynthetic ? "text-warning-fg" : selectedTone)}>
                    {selectedSynthetic ? <TriangleAlert aria-hidden="true" className="size-3.5" /> : <Clock aria-hidden="true" className="size-3.5" />}
                    {selectedSynthetic ? "SYNTHETIC RESEARCH BARS" : "HISTORICAL RESEARCH BARS: NOT LIVE PRICES."}
                  </strong>{" "}
                  <span className="mt-1 block text-fg-muted">
                    {lastBar.at
                      ? <>Last bar {lastBar.verb} <time className="num" dateTime={lastBar.at}>{utc(lastBar.at)}</time>, {ageText(lastBar.at, ctx.evidenceTime)} before this page was rendered. The chart never updates on its own.</>
                      : "No bar is available for this series."}
                  </span>
                </div>

                <div>
                  <span className="mb-1 block text-2xs font-semibold uppercase tracking-wider text-fg-subtle">What these bars can support</span>
                  <code className="text-2xs text-fg">CLAIM CEILING: {selected.tier_ceiling}</code>
                  <p className="ui m-0 mt-1 text-fg-muted">{replay && selected.window && selected.tier_ceiling === "NO_TIMING_AUTHORITY"
                    ? "Publication lag is unknown. These event-time bars cannot establish when a decision could have used the data."
                    : CEILING_MEANING[selected.tier_ceiling] ?? "Unrecognised ceiling: treat as no timing authority."}</p>
                </div>

                <ul className="context-links ui m-0 flex list-none flex-col gap-1.5 p-0" aria-label="Related research">
                  <li><span className="block text-2xs font-semibold uppercase tracking-wider text-fg-subtle">Data</span><strong className="font-medium text-fg" data-frame-source={selected.frame_kind}>{frameSource(selected, selectedSynthetic)}</strong></li>
                  {selected.window && selected.instrument ? (
                    <li>
                      <Link href={strategyLabHref(selection.paperStudy, selection.paperTrial, selection)}>
                        Strategy Lab studies on {selected.instrument}
                      </Link>{" "}
                      <span className="text-fg-subtle">{replay ? "(scoring unavailable)" : "(search-tier, gross)"}</span>
                    </li>
                  ) : (
                    <li className="text-fg-subtle">Strategy Lab studies: only T2 research windows are searched</li>
                  )}
                  <li><Link href={`/terminal?${terminalQuery(selection)}#market-scan`}>Forward capture status (Research Terminal)</Link></li>
                </ul>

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
              </div>
            </aside>
          )}
        </div>
      </article>

      <article className="ui mb-4 min-w-0 rounded-lg border border-line bg-surface" aria-label="Chart Series">
        <header className="flex flex-wrap items-center justify-between gap-2 border-b border-line-subtle px-4 py-2">
          <h2 className="ui m-0 text-sm font-semibold text-fg">Series</h2>
          <QualityStateBadge status={catalog.length > 0 ? "AVAILABLE" : catalogResult.state} />
        </header>
        <div className="p-4">
          {catalog.length > 0 ? (
            <div className="grid gap-4 lg:grid-cols-3">
              {groups.map((group) => (
                <section key={group.key} aria-label={group.title} className="min-w-0">
                  <h3 className="ui m-0 text-xs font-semibold text-fg">{group.title}</h3>
                  <p className="ui m-0 mb-2 text-2xs text-fg-subtle">{group.note}</p>
                  {group.items.length ? (
                    <ul className="chart-series-list ui m-0 flex list-none flex-col gap-1 p-0">
                      {group.items.map((item) => (
                        <li key={item.manifest_hash}>
                          <Link
                            href={chartHref(item.manifest_hash)}
                            aria-current={item.manifest_hash === selected?.manifest_hash ? "page" : undefined}
                          >{seriesName(item)}
                            {" "}&middot; {frameSource(item, isSyntheticSeries(item))} &middot; <code>CLAIM CEILING: {item.tier_ceiling}</code>
                          </Link>
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="ui m-0 rounded-md border border-dashed border-line px-3 py-2 text-2xs text-fg-subtle">None catalogued.</p>
                  )}
                </section>
              ))}
            </div>
          ) : (
            <p className="empty-notice">
              {catalogResult.state === "AVAILABLE" ? "No chartable bar frame is catalogued." : stateText(catalogResult)}
            </p>
          )}
          {catalog.length > 0 && (
            <div className="mt-4">
              <MarketOverview rows={overviewRows(catalog, datasetItems, ctx.evidenceTime, isSyntheticSeries)} />
            </div>
          )}
        </div>
      </article>

      <EvidenceReviewLinks current="chart" />
    </div>
  );
}

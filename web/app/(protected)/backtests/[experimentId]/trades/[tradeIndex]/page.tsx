import { notFound } from "next/navigation";
import Link from "next/link";
import {
  CHART_TIMEFRAMES,
  getChartCandles,
  getChartSeriesCatalog,
  getExperimentDetail,
  getTradeLedger,
  getWorkspaceContext,
  utc,
  type ChartCandles,
} from "../../../../../lib/data-access";
import { WorkspaceToolbar } from "../../../../../components/workspace-toolbar";
import { Panel, StateNotice } from "../../../../../components/ui/panel";
import { KeyValueGrid } from "../../../../../components/key-value-grid";
import { MarketChart, type MarketChartMarker } from "../../../../../components/market-chart";
import { EvidenceProblem, ExplorerBreadcrumb, TierBanner } from "../../../../../components/trade-explorer/explorer-parts";
import { ExactValue, ExactValuesDetails } from "../../../../../components/trade-explorer/exact-value";
import { Timestamp } from "../../../../../components/trade-explorer/timestamp";
import { chartIdentity, ledgerHref, matchingChartSeries, parseExplorerQuery, tradeMarkers, type TradeRow } from "../../../../../lib/trade-explorer";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;
const STEP_SECONDS: Record<string, number> = { "1m": 60, "1h": 3_600, "4h": 14_400, "1d": 86_400 };
const PREFERRED_TIMEFRAMES = ["1d", "4h", "1h", "1m"] as const;
const DAY_MS = 86_400_000;

const NOT_RECORDED_LABEL: Record<string, string> = {
  stop_loss: "Stop-loss", take_profit: "Take-profit", r_multiple: "R-multiple", quantity: "Quantity", fills: "Fills",
};

export async function generateMetadata({ params }: { params: Promise<{ tradeIndex: string }> }) {
  const { tradeIndex } = await params;
  return { title: /^\d{1,6}$/.test(tradeIndex) ? `Trade #${Number(tradeIndex)}` : "Trade" };
}

export default async function TradeDetailPage({
  params,
  searchParams,
}: {
  params: Promise<{ experimentId: string; tradeIndex: string }>;
  searchParams?: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { experimentId, tradeIndex: rawIndex } = await params;
  if (!UUID.test(experimentId) || !/^[0-9]{1,6}$/.test(rawIndex)) notFound();
  const tradeIndex = Number(rawIndex);
  const { query } = parseExplorerQuery((await searchParams) ?? {});
  const back = ledgerHref(experimentId, query);
  const here = `/backtests/${experimentId}/trades/${tradeIndex}${back.includes("?") ? back.slice(back.indexOf("?")) : ""}`;

  const ctx = await getWorkspaceContext();
  const [detail, ledgerResult] = await Promise.all([
    getExperimentDetail(ctx, { experimentId }),
    getTradeLedger(ctx, { experimentId, query, tradeIndex }),
  ]);
  if (detail.state === "EMPTY" || ledgerResult.state === "EMPTY") notFound();
  const ledger = ledgerResult.state === "AVAILABLE" ? ledgerResult.value : undefined;
  const trade: TradeRow | undefined = ledger?.trades[0];
  if (ledger?.state === "AVAILABLE" && !trade) notFound();

  // Chart: only a catalogued series of the very same dataset (and instrument) may annotate this ledger.
  let chartNote: string | undefined;
  let chart: { candles: ChartCandles; markers: MarketChartMarker[]; unlocated: string[]; timeframe: string } | undefined;
  if (ledger && trade) {
    const catalog = await getChartSeriesCatalog(ctx);
    if (catalog.state !== "AVAILABLE") {
      chartNote = `Chart bars unavailable: the series catalog could not be read (${catalog.state}).`;
    } else {
      const matches = matchingChartSeries(catalog.value.items, ledger).filter((item) => item.timeframes.length > 0);
      const series = matches[0];
      const timeframe = series ? PREFERRED_TIMEFRAMES.find((t) => series.timeframes.includes(t) && (CHART_TIMEFRAMES as readonly string[]).includes(t)) : undefined;
      if (!series || !timeframe) {
        chartNote = "Chart bars are unavailable for this dataset: no catalogued bar series carries this experiment's dataset identity. The ledger's recorded times and prices are shown without a chart; nothing is substituted from another dataset.";
      } else if (Number.isNaN(Date.parse(trade.exit_at ?? trade.last_held_bar_at))) {
        chartNote = "Chart bars unavailable: the ledger's recorded trade time is not a valid instant, so no chart window is derived.";
      } else {
        const lastInstant = Date.parse(trade.exit_at ?? trade.last_held_bar_at);
        const end = new Date(lastInstant + 3 * DAY_MS).toISOString().replace(/\.\d{3}Z$/, "Z");
        const served = await getChartCandles(ctx, { manifestHash: series.manifest_hash, timeframe, end, limit: 300 });
        if (served.state !== "AVAILABLE" || served.value.state !== "AVAILABLE") {
          chartNote = `Chart bars unavailable: ${served.state === "AVAILABLE" ? "the series reports UNAVAILABLE" : served.detail}.`;
        } else {
          // Re-validate the identity of what was actually served before drawing a single marker.
          const identity = chartIdentity(served.value.series, ledger);
          if (!identity.ok) chartNote = `Chart not drawn: ${identity.reason}.`;
          else {
            const marks = tradeMarkers(trade, served.value.candles);
            const markers: MarketChartMarker[] = marks.flatMap((mark) => mark.candle === null ? [] : [{
              candle_open_at: served.value.candles[mark.candle].open_at, kind: mark.kind, text: `${mark.kind === "ENTRY" ? "Entry" : "Exit"} ${mark.price}`,
            }]);
            const unlocated = marks.filter((mark) => mark.candle === null).map((mark) => `${mark.kind === "ENTRY" ? "Entry" : "Exit"} at ${utc(mark.at)}`);
            chart = { candles: served.value, markers, unlocated, timeframe };
          }
        }
      }
    }
  }

  const notRecorded = ledger?.not_recorded ?? {};
  return (
    <div className="workspace-container" data-testid="trade-detail">
      <ExplorerBreadcrumb steps={[
        { label: "Strategy Lab", href: "/strategy-lab" },
        { label: "Backtest results", href: `/backtests?selected=${experimentId}` },
        { label: "Trade ledger", href: back },
        { label: `Trade #${tradeIndex}` },
      ]} />
      <WorkspaceToolbar title={`Trade #${tradeIndex}`} subtitle="One recorded round trip from the trade ledger. Values are exactly as recorded; nothing is recomputed." status={ledger?.state ?? ledgerResult.state} asOf={ctx.evidenceTime}
        actions={<Link href={back} className="filter-reset-btn" data-testid="back-to-ledger">&larr; Back to ledger</Link>} />

      {!ledger || !trade ? (
        <EvidenceProblem title="Trade unavailable" result={ledgerResult} reason={ledger ? `${ledger.state}: ${ledger.reason ?? "no ledger"}` : undefined} retryHref={here} />
      ) : (
        <>
          <TierBanner classification={detail.state === "AVAILABLE" ? detail.value.evidence_classification : ledger.evidence_classification}
            tier={ledger.evidence_tier} ceiling={ledger.claim_ceiling} claim={ledger.claim} />

          <Panel as="section" className="mb-4" aria-label="Trade facts" title={`${trade.direction} · ${trade.status === "CLOSED" ? "Closed" : "Open at end of data"}`} bodyClassName="p-0">
            <KeyValueGrid columns={3} items={[
              { key: "entry-bar", label: "Entry bar index", value: trade.entry_bar_index },
              { key: "entry-at", label: "Entry time (UTC)", value: <Timestamp value={trade.entry_at} /> },
              { key: "entry-price", label: "Entry price (close of the entry bar)", value: <ExactValue exact={trade.entry_price} kind="price" label="entry price" /> },
              { key: "last-bar", label: "Last held bar index", value: trade.last_held_bar_index },
              { key: "exit-at", label: "Exit time (UTC)", value: trade.exit_at ? <Timestamp value={trade.exit_at} /> : "Not exited: open at end of data" },
              { key: "exit-price", label: "Exit price", value: trade.exit_price ? <ExactValue exact={trade.exit_price} kind="price" label="exit price" /> : "Not realized" },
              { key: "last-price", label: "Last held bar close", value: <ExactValue exact={trade.last_held_bar_price} kind="price" label="last held bar close" /> },
              { key: "holding", label: "Holding", value: `${trade.holding_periods} period(s) · ${trade.holding_seconds} s` },
              { key: "exposure", label: "Exposure (fraction of equity)", value: <ExactValue exact={trade.exposure} kind="exposure" label="exposure" /> },
              { key: "entry-turnover", label: "Entry turnover", value: <ExactValue exact={trade.entry_turnover} kind="exposure" label="entry turnover" /> },
              { key: "entry-cost", label: "Entry cost", value: <ExactValue exact={trade.entry_cost} kind="percent" label="entry cost" /> },
              { key: "exit-turnover", label: "Exit turnover", value: trade.exit_turnover ? <ExactValue exact={trade.exit_turnover} kind="exposure" label="exit turnover" /> : "Not realized" },
              { key: "exit-cost", label: "Exit cost", value: trade.exit_cost ? <ExactValue exact={trade.exit_cost} kind="percent" label="exit cost" /> : "Not realized" },
              { key: "exit-attr", label: "Exit cost attribution", value: trade.exit_cost_attribution },
              { key: "gross", label: "Gross return", value: <ExactValue exact={trade.gross_return} kind="percent" label="gross return" signed /> },
              { key: "net", label: "Net return", value: <ExactValue exact={trade.net_return} kind="percent" label="net return" signed /> },
            ]} />
            <div className="px-3 pb-3">
              <ExactValuesDetails items={[
                { key: "entry-price", label: "Entry price", exact: trade.entry_price },
                { key: "exit-price", label: "Exit price", exact: trade.exit_price },
                { key: "last-price", label: "Last held bar close", exact: trade.last_held_bar_price },
                { key: "exposure", label: "Exposure", exact: trade.exposure },
                { key: "entry-turnover", label: "Entry turnover", exact: trade.entry_turnover },
                { key: "entry-cost", label: "Entry cost", exact: trade.entry_cost },
                { key: "exit-turnover", label: "Exit turnover", exact: trade.exit_turnover },
                { key: "exit-cost", label: "Exit cost", exact: trade.exit_cost },
                { key: "gross", label: "Gross return", exact: trade.gross_return },
                { key: "net", label: "Net return", exact: trade.net_return },
                { key: "entry-at", label: "Entry time as recorded", exact: trade.entry_at },
                { key: "exit-at", label: "Exit time as recorded", exact: trade.exit_at },
              ]} />
            </div>
          </Panel>

          <Panel as="section" className="mb-4" aria-label="Not recorded" title="Not recorded by this execution model"
            description="These do not exist in a close-to-close backtest and are never reconstructed.">
            <ul className="m-0 grid list-none gap-1 p-0 text-xs sm:grid-cols-2" data-testid="not-recorded">
              {Object.entries(NOT_RECORDED_LABEL).map(([key, label]) => (
                <li key={key} className="flex justify-between gap-3 rounded-md border border-line-subtle px-3 py-1.5">
                  <span className="text-fg-muted">{label}</span><span className="num font-semibold text-fg">{notRecorded[key] ?? "NOT_RECORDED"}</span>
                </li>
              ))}
            </ul>
          </Panel>

          <Panel as="section" aria-label="Price chart" title="Chart with recorded entry and exit" description="Markers use only the ledger's recorded instants and prices, placed on the candle that contains them.">
            {chart ? (
              <>
                <MarketChart
                  points={chart.candles.candles.map((c) => ({ ...c }))}
                  stepSeconds={STEP_SECONDS[chart.timeframe]}
                  annotations={chart.markers}
                  title={`${chart.candles.series.instrument ?? "Instrument"} ${chart.timeframe} candles with recorded entry${trade.exit_at ? " and exit" : ""} markers for trade ${tradeIndex}, times in UTC`}
                />
                {chart.unlocated.length > 0 ? (
                  <StateNotice tone="warning" title="Some markers are outside the loaded candles" role="note" className="mt-3">
                    {chart.unlocated.join("; ")}: the recorded values above remain authoritative; no marker is snapped to another candle.
                  </StateNotice>
                ) : null}
              </>
            ) : (
              <div data-testid="chart-unavailable"><StateNotice tone="warning" title="Chart unavailable" role="status">{chartNote}</StateNotice></div>
            )}
          </Panel>
        </>
      )}
    </div>
  );
}

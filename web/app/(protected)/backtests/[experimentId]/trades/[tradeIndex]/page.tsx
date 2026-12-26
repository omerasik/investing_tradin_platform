import { notFound } from "next/navigation";
import { inReaderLanguage } from "../../../../../lib/page-title";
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
import { DataTable } from "../../../../../components/data-table";
import { Facts, OriginBadge, RecordSection, RecordView } from "../../../../../components/browse";
import { buttonClass } from "../../../../../components/ui/button";
import { StateNotice, TechnicalDetails } from "../../../../../components/ui/panel";
import { MarketChart, type MarketChartMarker } from "../../../../../components/market-chart";
import { DIRECTION_WORD } from "../../../../../components/trade-explorer/ledger-section";
import { EvidenceNote, EvidenceProblem } from "../../../../../components/trade-explorer/explorer-parts";
import { ExactValue, ExactValues } from "../../../../../components/trade-explorer/exact-value";
import { Timestamp } from "../../../../../components/trade-explorer/timestamp";
import { reasonText } from "../../../../../lib/research-reasons";
import { chartIdentity, durationText, ledgerHref, matchingChartSeries, parseExplorerQuery, tradeHref, tradeMarkers, type TradeRow } from "../../../../../lib/trade-explorer";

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
  return { title: await inReaderLanguage(/^\d{1,6}$/.test(tradeIndex) ? `Trade #${Number(tradeIndex)}` : "Trade") };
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
  const here = tradeHref(experimentId, tradeIndex, query);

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
      chartNote = `The list of price series could not be read. ${reasonText(catalog.detail)}`;
    } else {
      const matches = matchingChartSeries(catalog.value.items, ledger).filter((item) => item.timeframes.length > 0);
      const series = matches[0];
      const timeframe = series ? PREFERRED_TIMEFRAMES.find((t) => series.timeframes.includes(t) && (CHART_TIMEFRAMES as readonly string[]).includes(t)) : undefined;
      if (!series || !timeframe) {
        chartNote = "No price series in the catalogue belongs to the dataset of this backtest. Prices from another dataset are never used instead.";
      } else if (Number.isNaN(Date.parse(trade.exit_at ?? trade.last_held_bar_at))) {
        chartNote = "The recorded time of this trade is not a valid time, so its place on a chart is unknown.";
      } else {
        const lastInstant = Date.parse(trade.exit_at ?? trade.last_held_bar_at);
        const end = new Date(lastInstant + 3 * DAY_MS).toISOString().replace(/\.\d{3}Z$/, "Z");
        const served = await getChartCandles(ctx, { manifestHash: series.manifest_hash, timeframe, end, limit: 300 });
        if (served.state !== "AVAILABLE" || served.value.state !== "AVAILABLE") {
          chartNote = served.state === "AVAILABLE" ? "The price series has no candles for this time." : `The candles could not be read. ${reasonText(served.detail)}`;
        } else {
          // Re-validate the identity of what was actually served before drawing a single marker.
          const identity = chartIdentity(served.value.series, ledger);
          if (!identity.ok) chartNote = `The candles that came back belong to other data, so they are not drawn. ${reasonText(identity.reason)}`;
          else {
            const marks = tradeMarkers(trade, served.value.candles);
            const markers: MarketChartMarker[] = marks.flatMap((mark) => mark.candle === null ? [] : [{
              candle_open_at: served.value.candles[mark.candle].open_at, kind: mark.kind, side: (mark.kind === "ENTRY") === (trade.direction === "LONG") ? "BUY" as const : "SELL" as const,
              text: `${mark.kind === "ENTRY" ? "Opened" : "Closed"} ${mark.price}`,
            }]);
            const unlocated = marks.filter((mark) => mark.candle === null).map((mark) => `${mark.kind === "ENTRY" ? "Opened" : "Closed"} at ${utc(mark.at)}`);
            chart = { candles: served.value, markers, unlocated, timeframe };
          }
        }
      }
    }
  }

  const opened = trade?.direction === "SHORT" ? "Sold short" : "Bought";
  const missing = Object.entries(NOT_RECORDED_LABEL).filter(([key]) => (ledger?.not_recorded[key] ?? "NOT_RECORDED") === "NOT_RECORDED").map(([, label]) => label);
  const neighbour = (index: number, label: string) => (
    <Link href={tradeHref(experimentId, index, query)} className={buttonClass({ variant: "ghost" })}>{label}</Link>
  );
  return (
    <div className="workspace-container" data-testid="trade-detail">
      <WorkspaceToolbar title={`Trade #${tradeIndex}`} subtitle="One simulated trade of a backtest, exactly as it was recorded." asOf={ctx.evidenceTime}
        actions={<Link href={back} className={buttonClass()} data-testid="back-to-ledger">All trades</Link>} />

      {!ledger || !trade ? (
        <EvidenceProblem title="This trade could not be read" result={ledgerResult} reason={ledger?.reason ?? undefined} retryHref={here} />
      ) : (
        <RecordView label="Trade" title={`${DIRECTION_WORD[trade.direction] ?? trade.direction}, ${trade.status === "CLOSED" ? "closed" : "still open at the end"}`}
          badges={<OriginBadge classification={detail.state === "AVAILABLE" ? detail.value.evidence_classification : ledger.evidence_classification} />}
          note={<>{ledger.instrument_id ?? "Instrument not recorded"}, strategy {ledger.strategy_version ?? "not recorded"}. {trade.direction === "SHORT" ? "A short position gains when the price falls." : "A long position gains when the price rises."}</>}
          actions={<nav aria-label="Other trades" className="flex gap-1">
            {tradeIndex > 0 ? neighbour(tradeIndex - 1, "Previous trade") : null}
            {tradeIndex + 1 < ledger.trade_count ? neighbour(tradeIndex + 1, "Next trade") : null}
          </nav>}>
          <EvidenceNote tier={ledger.evidence_tier} ceiling={ledger.claim_ceiling} claim={ledger.claim} />

          <RecordSection title="Result" description="Measured against the whole value of the strategy, not the position alone.">
            <Facts items={[
              { label: trade.status === "CLOSED" ? "Result after costs" : "Result so far, after costs", value: <ExactValue exact={trade.net_return} kind="percent" label="net return" signed /> },
              { label: "Result before costs", value: <ExactValue exact={trade.gross_return} kind="percent" label="gross return" signed /> },
              { label: "Share of equity in the position", value: <ExactValue exact={trade.exposure} kind="share" label="share of equity" /> },
              { label: "Held", value: `${durationText(trade.holding_seconds) ?? "An unknown time"}, ${trade.holding_periods} ${trade.holding_periods === 1 ? "bar" : "bars"}` },
            ]} />
          </RecordSection>

          <RecordSection title="Opening and closing" description="Prices are the closing price of the bar. Costs are a share of the strategy's value.">
            <DataTable caption="Opening and closing" captionHidden ariaLabel="Opening and closing" className="mb-0" testId="trade-legs">
              <thead><tr><th scope="col">Step</th><th scope="col">Time (UTC)</th><th scope="col" className="r">Bar</th><th scope="col" className="r">Price</th><th scope="col" className="r">Position changed by</th><th scope="col" className="r">Cost</th></tr></thead>
              <tbody>
                <tr>
                  <th scope="row">{opened}</th>
                  <td><Timestamp value={trade.entry_at} /></td>
                  <td className="r num">{trade.entry_bar_index}</td>
                  <td className="r num"><ExactValue exact={trade.entry_price} kind="price" label="opening price" /></td>
                  <td className="r num"><ExactValue exact={trade.entry_turnover} kind="share" label="change of the position at the opening" /></td>
                  <td className="r num"><ExactValue exact={trade.entry_cost} kind="cost" label="opening cost" /></td>
                </tr>
                {trade.exit_at ? (
                  <tr>
                    <th scope="row">{trade.direction === "SHORT" ? "Bought back" : "Sold"}</th>
                    <td><Timestamp value={trade.exit_at} /></td>
                    <td className="r num">{trade.last_held_bar_index}</td>
                    <td className="r num"><ExactValue exact={trade.exit_price} kind="price" label="closing price" /></td>
                    {trade.exit_cost_attribution === "IN_NEXT_ENTRY" ? <td colSpan={2} className="r text-fg-muted" title={trade.exit_cost_attribution}>Counted in the next trade</td> : <>
                      <td className="r num"><ExactValue exact={trade.exit_turnover} kind="share" label="change of the position at the closing" /></td>
                      <td className="r num"><ExactValue exact={trade.exit_cost} kind="cost" label="closing cost" /></td>
                    </>}
                  </tr>
                ) : (
                  <tr>
                    <th scope="row">Not closed</th>
                    <td><Timestamp value={trade.last_held_bar_at} /></td>
                    <td className="r num">{trade.last_held_bar_index}</td>
                    <td className="r num"><ExactValue exact={trade.last_held_bar_price} kind="price" label="last price" /></td>
                    <td colSpan={2} className="r text-fg-muted">The last price in the data. No closing cost yet.</td>
                  </tr>
                )}
              </tbody>
            </DataTable>
            {missing.length > 0 ? (
              <p className="ui m-0 mt-2 text-xs text-fg-muted" data-testid="not-recorded">
                This test only sees closing prices, so it has none of these: {missing.join(", ").toLowerCase()}. They are not estimated.
              </p>
            ) : null}
          </RecordSection>

          <RecordSection title="On the chart" description="Arrows show the recorded times and prices. An arrow up is a buy, an arrow down is a sale.">
            {chart ? (
              <>
                <MarketChart
                  points={chart.candles.candles.map((c) => ({ ...c }))}
                  stepSeconds={STEP_SECONDS[chart.timeframe]}
                  annotations={chart.markers}
                  title={`${chart.candles.series.instrument ?? "Instrument"} ${chart.timeframe} candles with the recorded opening${trade.exit_at ? " and closing" : ""} of trade ${tradeIndex}, times in UTC`}
                />
                {chart.unlocated.length > 0 ? (
                  <StateNotice tone="warning" title="Some arrows are outside the loaded candles" role="note" className="mt-3">
                    {chart.unlocated.join("; ")}. The recorded values above still hold. No arrow is moved to another candle.
                  </StateNotice>
                ) : null}
              </>
            ) : (
              <div data-testid="chart-unavailable"><StateNotice title="No chart for this trade" role="status">{chartNote}</StateNotice></div>
            )}
          </RecordSection>

          <TechnicalDetails summary="Exact recorded values">
            <ExactValues items={[
              { label: "Net return", exact: trade.net_return },
              { label: "Gross return", exact: trade.gross_return },
              { label: "Opening price", exact: trade.entry_price },
              { label: "Closing price", exact: trade.exit_price },
              { label: "Last held bar close", exact: trade.last_held_bar_price },
              { label: "Exposure", exact: trade.exposure },
              { label: "Opening turnover", exact: trade.entry_turnover },
              { label: "Closing turnover", exact: trade.exit_turnover },
              { label: "Opening cost", exact: trade.entry_cost },
              { label: "Closing cost", exact: trade.exit_cost },
              { label: "Closing cost counted in", exact: trade.exit_cost_attribution },
              { label: "Opened at", exact: trade.entry_at },
              { label: "Closed at", exact: trade.exit_at },
            ]} />
          </TechnicalDetails>
        </RecordView>
      )}
    </div>
  );
}

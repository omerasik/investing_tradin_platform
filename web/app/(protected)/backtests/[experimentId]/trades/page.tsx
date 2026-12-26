import { notFound } from "next/navigation";
import Link from "next/link";
import {
  getEquityDrawdownSeries,
  getExperimentDetail,
  getPerformanceAnalytics,
  getTradeLedger,
  getWorkspaceContext,
} from "../../../../lib/data-access";
import { Facts, OriginBadge, PointList, RecordTabs, RecordView } from "../../../../components/browse";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { StateNotice, TechnicalDetails } from "../../../../components/ui/panel";
import { buttonClass } from "../../../../components/ui/button";
import { EquityDrawdownChart } from "../../../../components/trade-explorer/equity-drawdown-chart";
import { LedgerSection } from "../../../../components/trade-explorer/ledger-section";
import { EvidenceNote, EvidenceProblem } from "../../../../components/trade-explorer/explorer-parts";
import { ExactValue, ExactValues } from "../../../../components/trade-explorer/exact-value";
import { Timestamp } from "../../../../components/trade-explorer/timestamp";
import { PerformanceWorkspace } from "../../../../components/trade-explorer/performance/performance-workspace";
import { parsePerformanceQuery, performanceBackendQuery } from "../../../../lib/performance-analytics";
import { reasonText } from "../../../../lib/research-reasons";
import { explorerHref, explorerView, ledgerHref, parseExplorerQuery, type EquityDrawdownPage, type EquityPoint } from "../../../../lib/trade-explorer";
import { titled } from "../../../../lib/page-title";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

const text = (value: unknown): string | null => (typeof value === "string" ? value : null);

export const generateMetadata = titled("Trade Explorer");

/** What the simulated value did, bar by bar. Every figure is the recorded text. */
function Result({ points, first }: { points: EquityPoint[]; first: EquityDrawdownPage }) {
  const { summary } = first;
  const open = summary.open_exposure_at_end;
  return (
    <>
      <div data-testid="equity-summary">
        <Facts items={[
          { label: "Value at the end, from a start of 1", value: <ExactValue exact={text(summary.final_strategy_equity)} kind="equity" label="value at the end" /> },
          { label: "Largest fall from a peak", value: <ExactValue exact={text(summary.max_drawdown)} kind="percent" label="largest fall" signed /> },
          { label: "Back at that peak", value: summary.recovered_at_bar_index == null ? "Not before the data ends" : `At bar ${summary.recovered_at_bar_index}` },
          { label: "Value from closed trades only", value: <ExactValue exact={text(summary.final_realized_balance)} kind="equity" label="value from closed trades" /> },
          { label: "Position at the end", value: open === true ? "Still open, counted at the last price" : open === false ? "None" : null },
          { label: "When the fall happened", value: summary.peak_bar_index == null || summary.trough_bar_index == null ? null : `From bar ${summary.peak_bar_index} to bar ${summary.trough_bar_index}` },
        ]} />
      </div>
      <EquityDrawdownChart points={points}
        title={`Value of the strategy and its fall from the last peak, ${points.length} bars`} />
      <TechnicalDetails summary="Exact values, limits and checks">
        <div className="flex flex-col gap-4">
          <ExactValues items={[
            { label: "Value at the end", exact: text(summary.final_strategy_equity) },
            { label: "Value from closed trades only", exact: text(summary.final_realized_balance) },
            { label: "Largest fall from a peak", exact: text(summary.max_drawdown) },
            { label: "Below the peak at the end", exact: text(summary.final_drawdown) },
            { label: "First bar", exact: first.first_bar_at },
            { label: "Last bar", exact: first.last_bar_at },
          ]} />
          <PointList empty="No limit is recorded." items={[
            ...first.limitations,
            ...[first.intraperiod_risk.reason, first.bar_timestamps.reason].filter(Boolean).map((code) => <span key={code} title={code}>{reasonText(code)}</span>),
          ]} />
          <p className="ui m-0 [overflow-wrap:anywhere]">Content hash <code>{first.content_hash}</code></p>
          <pre className="num ui m-0 overflow-x-auto text-xs" tabIndex={0} aria-label="Checks against the backtest engine">{JSON.stringify(first.reconciliation, null, 2)}</pre>
        </div>
      </TechnicalDetails>
    </>
  );
}

export default async function TradeExplorerPage({
  params,
  searchParams,
}: {
  params: Promise<{ experimentId: string }>;
  searchParams?: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { experimentId } = await params;
  if (!UUID.test(experimentId)) notFound();
  const rawSearch = (await searchParams) ?? {};
  const view = explorerView(rawSearch);
  const { query, notices: ledgerNotices } = parseExplorerQuery(rawSearch);
  const { assumptions, notices: performanceNotices } = parsePerformanceQuery(rawSearch);
  const notices = view === "trades" ? ledgerNotices : view === "time" ? performanceNotices : [];
  const chosen = view === "time" ? performanceBackendQuery(assumptions) : "";
  const here = view === "trades" ? ledgerHref(experimentId, query)
    : chosen && assumptions ? `${explorerHref(experimentId, view)}&pa_window=${assumptions.window}&pa_ppy=${assumptions.periodsPerYear}&pa_rf=${assumptions.riskFree}`
      : explorerHref(experimentId, view);

  // The ledger names the instrument, the bars and what may be claimed, so it is read for every part; one row is enough outside the list.
  const ctx = await getWorkspaceContext();
  const [detail, ledger, equity, performance] = await Promise.all([
    getExperimentDetail(ctx, { experimentId }),
    getTradeLedger(ctx, view === "trades" ? { experimentId, query } : { experimentId, query, tradeIndex: 0 }),
    view === "result" ? getEquityDrawdownSeries(ctx, { experimentId }) : null,
    view === "time" ? getPerformanceAnalytics(ctx, { experimentId, assumptions }) : null,
  ]);
  if (detail.state === "EMPTY") notFound();
  const experiment = detail.state === "AVAILABLE" ? detail.value : undefined;
  const ledgerPage = ledger.state === "AVAILABLE" ? ledger.value : undefined;
  const recorded = ledgerPage?.state === "AVAILABLE" ? ledgerPage : undefined;

  return (
    <div className="workspace-container" data-testid="trade-explorer">
      <WorkspaceToolbar title="Trade Explorer" subtitle="The trades of one backtest and how its value moved. Simulated on past prices: nothing here was bought or sold." asOf={ctx.evidenceTime}
        actions={<Link href={`/backtests?selected=${experimentId}`} className={buttonClass()}>Back to the backtest</Link>} />

      <RecordView label="Backtest trades" title={experiment?.strategy_version ?? "Backtest"}
        badges={<OriginBadge classification={experiment?.evidence_classification ?? ledgerPage?.evidence_classification} />}
        note={<>
          {experiment ? <>Tested on {experiment.dataset_version}, costs from {experiment.cost_model_version}. </> : null}
          {recorded ? <>{recorded.instrument_id ?? "Instrument not recorded"}, {recorded.bar_count ?? "an unknown number of"} bars from <Timestamp value={recorded.first_bar_at} /> to <Timestamp value={recorded.last_bar_at} />.</> : null}
        </>}>
        <RecordTabs label="Parts of this backtest" items={[
          { href: explorerHref(experimentId), text: "Result", active: view === "result" },
          { href: explorerHref(experimentId, "time"), text: "Over time", active: view === "time" },
          { href: explorerHref(experimentId, "trades"), text: recorded ? `Trades (${recorded.trade_count})` : "Trades", active: view === "trades" },
        ]} />

        {recorded ? <EvidenceNote tier={recorded.evidence_tier} ceiling={recorded.claim_ceiling} claim={recorded.claim} /> : null}
        {notices.length > 0 ? (
          <StateNotice tone="warning" title="Some settings were ignored" role="note"><PointList items={notices} empty="" /></StateNotice>
        ) : null}
        {detail.state !== "AVAILABLE" ? <EvidenceProblem title="The backtest itself could not be read" result={detail} retryHref={here} /> : null}

        {equity ? (equity.state === "AVAILABLE" ? <Result points={equity.value.points} first={equity.value.first} />
          : <EvidenceProblem title="The value over time is not available" result={equity} retryHref={here} />) : null}
        {performance ? (performance.state === "AVAILABLE"
          ? <PerformanceWorkspace view={performance.value} assumptions={assumptions} formAction={`/backtests/${experimentId}/trades#performance-rolling`} />
          : <EvidenceProblem title="These figures are not available" result={performance} retryHref={here} />) : null}
        {view === "trades" ? (ledger.state === "AVAILABLE" ? <LedgerSection experimentId={experimentId} query={query} ledger={ledger.value} />
          : <EvidenceProblem title="The trades could not be read" result={ledger} retryHref={here} />) : null}
      </RecordView>
    </div>
  );
}

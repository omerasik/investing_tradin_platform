import { notFound } from "next/navigation";
import Link from "next/link";
import {
  getEquityDrawdownSeries,
  getExperimentDetail,
  getPerformanceAnalytics,
  getTradeLedger,
  getWorkspaceContext,
  stateText,
} from "../../../../lib/data-access";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { Panel, StateNotice, TechnicalDetails } from "../../../../components/ui/panel";
import { KeyValueGrid } from "../../../../components/key-value-grid";
import { EquityDrawdownChart } from "../../../../components/trade-explorer/equity-drawdown-chart";
import { LedgerSection } from "../../../../components/trade-explorer/ledger-section";
import { EvidenceProblem, ExplorerBreadcrumb, TierBanner } from "../../../../components/trade-explorer/explorer-parts";
import { ExactValue, ExactValuesDetails } from "../../../../components/trade-explorer/exact-value";
import { Timestamp } from "../../../../components/trade-explorer/timestamp";
import { PerformanceWorkspace } from "../../../../components/trade-explorer/performance/performance-workspace";
import { parsePerformanceQuery } from "../../../../lib/performance-analytics";
import { explorerSearch, ledgerHref, parseExplorerQuery } from "../../../../lib/trade-explorer";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

const text = (value: unknown): string | null => (typeof value === "string" ? value : null);

export const metadata = { title: "Trade Explorer" };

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
  const { query, notices: ledgerNotices } = parseExplorerQuery(rawSearch);
  const { assumptions, notices: performanceNotices } = parsePerformanceQuery(rawSearch);
  const notices = [...ledgerNotices, ...performanceNotices];
  const here = ledgerHref(experimentId, query);

  const ctx = await getWorkspaceContext();
  const [detail, ledger, equity, performance] = await Promise.all([
    getExperimentDetail(ctx, { experimentId }),
    getTradeLedger(ctx, { experimentId, query }),
    getEquityDrawdownSeries(ctx, { experimentId }),
    getPerformanceAnalytics(ctx, { experimentId, assumptions }),
  ]);
  if (detail.state === "EMPTY") notFound();
  const experiment = detail.state === "AVAILABLE" ? detail.value : undefined;
  const ledgerPage = ledger.state === "AVAILABLE" ? ledger.value : undefined;
  const summary = equity.state === "AVAILABLE" ? equity.value.first.summary : undefined;
  const classification = experiment?.evidence_classification ?? ledgerPage?.evidence_classification ?? "UNAVAILABLE";

  return (
    <div className="workspace-container" data-testid="trade-explorer">
      <ExplorerBreadcrumb steps={[
        { label: "Strategy Lab", href: "/strategy-lab" },
        { label: "Backtest results", href: `/backtests?selected=${experimentId}` },
        { label: "Trade ledger" },
      ]} />
      <WorkspaceToolbar
        title="Trade Explorer"
        subtitle="Recorded trades, equity and drawdown of one backtest. Read-only research evidence: nothing here is a fill, an order or a recommendation."
        status={ledger.state === "AVAILABLE" ? ledger.value.state : ledger.state}
        asOf={ctx.evidenceTime}
      />

      {notices.length > 0 ? (
        <StateNotice tone="warning" title="Some filters were ignored" role="note" className="mb-4">
          <ul className="m-0 list-disc pl-4">{notices.map((notice) => <li key={notice}>{notice}</li>)}</ul>
        </StateNotice>
      ) : null}

      {experiment || ledgerPage ? (
        <TierBanner
          classification={classification}
          tier={ledgerPage?.evidence_tier ?? (equity.state === "AVAILABLE" ? equity.value.first.evidence_tier : null)}
          ceiling={ledgerPage?.claim_ceiling ?? null}
          claim={ledgerPage?.claim ?? null}
        />
      ) : null}

      {detail.state === "AVAILABLE" ? (
        <Panel as="section" className="mb-4" title="Experiment" aria-label="Experiment identity" bodyClassName="p-0">
          <KeyValueGrid columns={3} items={[
            { key: "strategy", label: "Strategy version", value: experiment!.strategy_version },
            { key: "dataset", label: "Dataset version", value: experiment!.dataset_version },
            { key: "cost", label: "Cost model", value: experiment!.cost_model_version },
            { key: "instrument", label: "Instrument", value: ledgerPage?.instrument_id ?? "UNAVAILABLE" },
            { key: "bars", label: "Bars", value: ledgerPage?.bar_count ?? "UNAVAILABLE" },
            { key: "window", label: "First → last bar", value: ledgerPage?.first_bar_at ? <><Timestamp value={ledgerPage.first_bar_at} /> → <Timestamp value={ledgerPage.last_bar_at} /></> : "UNAVAILABLE" },
          ]} />
        </Panel>
      ) : (
        <div className="mb-4"><EvidenceProblem title="Experiment detail unavailable" result={detail} retryHref={here} /></div>
      )}

      <Panel as="section" className="mb-4" aria-label="Equity and drawdown" title="Equity and drawdown"
        description="Simulated strategy equity marked at every bar close (open exposure included), the closed-trade realized balance (not mark-to-market) and drawdown from the declared bar-close series.">
        {equity.state === "AVAILABLE" ? (
          <>
            <EquityDrawdownChart
              points={equity.value.points}
              title={`Equity and drawdown by bar index, ${equity.value.points.length} bars, evidence tier ${equity.value.first.evidence_tier ?? "unavailable"}`}
            />
            <KeyValueGrid columns={4} items={[
              { key: "max-dd", label: "Max drawdown", value: <ExactValue exact={text(summary?.max_drawdown)} kind="percent" label="max drawdown" signed /> },
              { key: "peak", label: "Peak → trough (bar)", value: `${summary?.peak_bar_index ?? "?"} → ${summary?.trough_bar_index ?? "?"}` },
              { key: "recovered", label: "Recovered at bar", value: summary?.recovered_at_bar_index == null ? "Not recovered in this series" : String(summary.recovered_at_bar_index) },
              { key: "final-eq", label: "Final strategy equity", value: <ExactValue exact={text(summary?.final_strategy_equity)} kind="equity" label="final strategy equity" /> },
              { key: "final-real", label: "Final realized balance (closed trades only)", value: <ExactValue exact={text(summary?.final_realized_balance)} kind="equity" label="final realized balance" /> },
              { key: "open", label: "Open exposure at end", value: summary?.open_exposure_at_end === true ? "Yes (in equity, not in realized balance)" : summary?.open_exposure_at_end === false ? "No" : "UNAVAILABLE" },
              { key: "freq", label: "Valuation frequency", value: equity.value.first.valuation_frequency ?? "UNAVAILABLE" },
              { key: "intra", label: "Intraperiod risk", value: equity.value.first.intraperiod_risk.state ?? "UNAVAILABLE" },
            ]} />
            <ExactValuesDetails items={[
              { key: "max-dd", label: "Max drawdown", exact: text(summary?.max_drawdown) },
              { key: "final-eq", label: "Final strategy equity", exact: text(summary?.final_strategy_equity) },
              { key: "final-real", label: "Final realized balance", exact: text(summary?.final_realized_balance) },
              { key: "final-dd", label: "Final drawdown", exact: text(summary?.final_drawdown) },
              { key: "first", label: "First bar as recorded", exact: ledgerPage?.first_bar_at },
              { key: "last", label: "Last bar as recorded", exact: ledgerPage?.last_bar_at },
            ]} />
            <TechnicalDetails summary="Limitations and reconciliation">
              <ul className="m-0 list-disc pl-4 text-xs">{equity.value.first.limitations.map((text) => <li key={text}>{text}</li>)}</ul>
              <p className="mt-2 text-2xs">Intraperiod risk: {equity.value.first.intraperiod_risk.reason ?? "UNAVAILABLE"}</p>
              <p className="text-2xs">Bar timestamps: {equity.value.first.bar_timestamps.reason ?? "UNAVAILABLE"}</p>
              <p className="num text-2xs">Content hash {equity.value.first.content_hash}</p>
              <pre className="num m-0 overflow-x-auto text-2xs">{JSON.stringify(equity.value.first.reconciliation, null, 2)}</pre>
            </TechnicalDetails>
          </>
        ) : (
          <EvidenceProblem
            title="Equity and drawdown unavailable"
            result={equity}
            reason={equity.state === "EMPTY" ? `UNAVAILABLE: ${equity.detail}` : stateText(equity)}
            retryHref={here}
          />
        )}
      </Panel>

      <Panel as="section" className="mb-4" id="performance" aria-label="Performance analytics" title="Performance analytics"
        description="Drawdown episodes, rolling Sharpe, Sortino and volatility, and calendar returns of this backtest, computed server-side from the persisted evidence. Research evidence only: nothing here is a recommendation or execution authority.">
        {performance.state === "AVAILABLE" ? (
          <PerformanceWorkspace
            view={performance.value} assumptions={assumptions}
            formAction={`/backtests/${experimentId}/trades#performance-rolling`}
            formHidden={Object.fromEntries(new URLSearchParams(explorerSearch(query)))}
          />
        ) : (
          <EvidenceProblem title="Performance analytics unavailable" result={performance} retryHref={here} />
        )}
      </Panel>

      <Panel as="section" aria-label="Trade ledger" title="Trade ledger" actions={ledgerPage ? <span className="badge tabular-num">{ledgerPage.trade_count} trades</span> : null}
        description="One row per maximal run of constant non-zero exposure. Stop, target, R-multiple, quantity and fills are not recorded by this execution model.">
        {ledger.state === "AVAILABLE" ? (
          <LedgerSection experimentId={experimentId} query={query} ledger={ledger.value} />
        ) : (
          <EvidenceProblem title="Trade ledger unavailable" result={ledger} retryHref={here} />
        )}
        <p className="mt-3 text-2xs text-fg-subtle">
          <Link href={`/backtests?selected=${experimentId}`} className="text-accent-fg hover:underline">&larr; Back to backtest results</Link>
        </p>
      </Panel>
    </div>
  );
}

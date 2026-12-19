import { notFound } from "next/navigation";
import Link from "next/link";
import {
  getExperimentDetail,
  getPerformanceAnalytics,
  getWorkspaceContext,
} from "../../../../lib/data-access";
import { WorkspaceToolbar } from "../../../../components/workspace-toolbar";
import { Panel, StateNotice, TechnicalDetails } from "../../../../components/ui/panel";
import { KeyValueGrid } from "../../../../components/key-value-grid";
import { EvidenceProblem, ExplorerBreadcrumb, TierBanner } from "../../../../components/trade-explorer/explorer-parts";
import { Timestamp } from "../../../../components/trade-explorer/timestamp";
import { AssumptionsForm } from "../../../../components/performance/assumptions-form";
import { BenchmarkPanel } from "../../../../components/performance/benchmark-panel";
import { MonthlyHeatmap, PeriodTable } from "../../../../components/performance/calendar-views";
import { MetricDefinitions } from "../../../../components/performance/definitions";
import { DrawdownPanel } from "../../../../components/performance/drawdown-panel";
import { SectionBadge, SectionUnavailable } from "../../../../components/performance/parts";
import { RollingChart } from "../../../../components/performance/rolling-chart";
import {
  contractProblem,
  parsePerformanceQuery,
  type BenchmarkSection,
  type CalendarSection,
  type DrawdownSection,
  type RollingSection,
} from "../../../../lib/performance-analytics";
import { ledgerHref } from "../../../../lib/trade-explorer";

export const dynamic = "force-dynamic";

const UUID = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

export const metadata = { title: "Performance Analytics" };

export default async function PerformanceAnalyticsPage({
  params,
  searchParams,
}: {
  params: Promise<{ experimentId: string }>;
  searchParams?: Promise<Record<string, string | string[] | undefined>>;
}) {
  const { experimentId } = await params;
  if (!UUID.test(experimentId)) notFound();
  const { query, notices } = parsePerformanceQuery((await searchParams) ?? {});
  const here = `/backtests/${experimentId}/performance`;

  const ctx = await getWorkspaceContext();
  const [detail, result] = await Promise.all([
    getExperimentDetail(ctx, { experimentId }),
    getPerformanceAnalytics(ctx, { experimentId, query }),
  ]);
  if (detail.state === "EMPTY" && result.state === "EMPTY") notFound();
  const experiment = detail.state === "AVAILABLE" ? detail.value : undefined;
  const view = result.state === "AVAILABLE" ? result.value : undefined;
  const problem = view ? contractProblem(view) : null;
  const usable = view && !problem && view.state !== "UNAVAILABLE" ? view : undefined;
  const drawdown = (usable?.drawdown ?? {}) as DrawdownSection;
  const rolling = (usable?.rolling ?? {}) as RollingSection;
  const calendar = (usable?.calendar ?? {}) as CalendarSection;
  const benchmark = (usable?.benchmark ?? {}) as BenchmarkSection;
  const classification = experiment?.evidence_classification ?? view?.evidence_classification ?? "UNAVAILABLE";

  return (
    <div className="workspace-container" data-testid="performance-analytics">
      <ExplorerBreadcrumb steps={[
        { label: "Strategy Lab", href: "/strategy-lab" },
        { label: "Backtest results", href: `/backtests?selected=${experimentId}` },
        { label: "Performance analytics" },
      ]} />
      <WorkspaceToolbar
        title="Performance Analytics"
        subtitle="Drawdown, rolling and calendar performance of one backtest, derived on read from its persisted evidence. Read-only research: nothing here is a fill, an order or a recommendation."
        status={view?.state ?? result.state}
        asOf={ctx.evidenceTime}
      />
      <nav aria-label="Experiment evidence views" className="ui mb-3 flex flex-wrap gap-3 text-xs">
        <Link href={ledgerHref(experimentId, { order: "asc", limit: 25, offset: 0 })} className="table-link" data-testid="open-trade-ledger">Trade ledger, equity and drawdown &rarr;</Link>
        <Link href={`/backtests?selected=${experimentId}`} className="table-link">Backtest results</Link>
      </nav>

      {notices.length > 0 ? (
        <StateNotice tone="warning" title="Some assumptions were ignored" role="note" className="mb-4">
          <ul className="m-0 list-disc pl-4">{notices.map((notice) => <li key={notice}>{notice}</li>)}</ul>
        </StateNotice>
      ) : null}

      {view ? (
        <TierBanner classification={classification} tier={view.evidence_tier} ceiling={view.claim_ceiling} claim={null} />
      ) : null}

      {experiment && view?.bar_count ? (
        <Panel as="section" className="mb-4" title="Experiment" aria-label="Experiment identity" bodyClassName="p-0">
          <KeyValueGrid columns={3} items={[
            { key: "strategy", label: "Strategy version", value: experiment.strategy_version },
            { key: "dataset", label: "Dataset version", value: experiment.dataset_version },
            { key: "cost", label: "Cost model", value: experiment.cost_model_version },
            { key: "instrument", label: "Instrument", value: view.instrument_id },
            { key: "bars", label: "Bars / return periods", value: `${view.bar_count} / ${view.period_count}` },
            { key: "window", label: "First → last bar", value: view.first_bar_at ? <><Timestamp value={view.first_bar_at} /> → <Timestamp value={view.last_bar_at} /></> : "UNAVAILABLE" },
          ]} />
        </Panel>
      ) : null}

      {!view ? (
        <EvidenceProblem title="Performance analytics unavailable" result={result} retryHref={here} />
      ) : problem ? (
        <EvidenceProblem title="Performance analytics refused" reason={`The response did not match the contract: ${problem}`} retryHref={here} />
      ) : view.state === "UNAVAILABLE" ? (
        <EvidenceProblem title="Performance analytics unavailable" reason={`UNAVAILABLE: ${view.reason ?? "no reason recorded"}`} retryHref={here} />
      ) : (
        <>
          <Panel as="section" className="mb-4" title="What is available" aria-label="Analytics availability"
            description="Each analysis stands on its own evidence: a missing input disables only that analysis.">
            <ul className="m-0 flex list-none flex-wrap gap-x-5 gap-y-2 p-0 text-xs" data-testid="availability">
              {([["Drawdown", drawdown.state], ["Rolling", rolling.state], ["Calendar", calendar.state], ["Benchmark", benchmark.state]] as const).map(([name, state]) => (
                <li key={name} className="flex items-center gap-2" data-section={name.toLowerCase()}><span className="font-medium text-fg-muted">{name}</span><SectionBadge state={state ?? "UNAVAILABLE"} /></li>
              ))}
              <li className="flex items-center gap-2"><span className="font-medium text-fg-muted">Time axis</span>
                <span className="badge" data-testid="axis-badge">{view.axis === "CALENDAR_DATE" ? "Dates bound to sealed timeline" : "Bar index (no verified timeline)"}</span></li>
            </ul>
          </Panel>

          <Panel as="section" className="mb-4" aria-label="Drawdown analysis" title="Drawdown depth, duration and recovery"
            actions={<SectionBadge state={drawdown.state ?? "UNAVAILABLE"} />}
            description="Episodes of the bar-close equity curve below its running peak (the opening mark counts as a peak). Depth and duration are in bars; a loss that recovers inside one bar is invisible.">
            {drawdown.state === "COMPLETE" || drawdown.state === "PARTIAL" ? <DrawdownPanel drawdown={drawdown} />
              : <SectionUnavailable title="Drawdown analysis unavailable" state={drawdown.state ?? "UNAVAILABLE"} reason={drawdown.reason} />}
          </Panel>

          <Panel as="section" className="mb-4" aria-label="Rolling analytics" title="Rolling return, volatility, Sharpe and Sortino"
            actions={<SectionBadge state={rolling.state ?? "UNAVAILABLE"} />}
            description="Trailing windows ending at every bar. The window, valuation frequency, annualisation and risk-free rate are yours: none is defaulted, and they are not checked against the dataset's bar interval.">
            <AssumptionsForm experimentId={experimentId} query={query} />
            <div className="mt-3">
              {rolling.state === "COMPLETE" || rolling.state === "PARTIAL" ? (
                <>
                  <KeyValueGrid columns={4} items={[
                    { key: "win", label: "Window", value: `${rolling.window_length} periods` },
                    { key: "freq", label: "Declared frequency", value: rolling.assumptions?.valuation_frequency },
                    { key: "ppy", label: "Periods per year", value: rolling.assumptions?.periods_per_year },
                    { key: "rf", label: "Risk-free per period", value: <span className="num">{rolling.assumptions?.risk_free_per_period}</span> },
                    { key: "complete", label: "Windows with every metric", value: `${rolling.complete_windows} of ${rolling.window_count}` },
                    { key: "ver", label: "Assumption status", value: rolling.assumptions?.verification === "UNVERIFIED_AGAINST_DATASET" ? "Declared by you, not verified against the dataset" : rolling.assumptions?.verification },
                  ]} />
                  <RollingChart windows={rolling.windows ?? []} metricNames={rolling.metric_names ?? []} axis={rolling.axis ?? "BAR_INDEX"} initialMetric={query.metric} windowLength={rolling.window_length ?? 0} />
                </>
              ) : (
                <SectionUnavailable title={rolling.state === "NOT_CONFIGURED" ? "Rolling analytics need your assumptions" : "Rolling analytics unavailable"}
                  state={rolling.state ?? "UNAVAILABLE"} reason={rolling.reason}>
                  {rolling.missing_assumptions?.length ? <p className="m-0 mt-1 text-2xs">Missing: {rolling.missing_assumptions.join(", ")}</p> : null}
                </SectionUnavailable>
              )}
            </div>
          </Panel>

          <Panel as="section" className="mb-4" aria-label="Calendar performance" title="Monthly, quarterly, annual and year-to-date returns"
            actions={<SectionBadge state={calendar.state ?? "UNAVAILABLE"} />}
            description="Returns compounded inside each calendar period of a verified bar timeline. Periods that are not wholly covered by the evidence are marked partial, never complete.">
            {calendar.state === "COMPLETE" || calendar.state === "PARTIAL" ? (
              <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
                <MonthlyHeatmap calendar={calendar} />
                <div className="grid grid-cols-[minmax(0,1fr)] gap-3 lg:grid-cols-2">
                  <PeriodTable caption="Quarterly returns" kind="quarterly" buckets={calendar.quarterly ?? []} />
                  <PeriodTable caption="Annual returns" kind="annual" buckets={calendar.annual ?? []} />
                </div>
                {calendar.year_to_date ? <PeriodTable caption="Year to date" kind="ytd" buckets={[calendar.year_to_date]} /> : null}
                <p className="m-0 text-2xs text-fg-subtle">Year to date runs to {calendar.as_of} ({calendar.as_of_basis?.replaceAll("_", " ").toLowerCase()}).</p>
              </div>
            ) : (
              <SectionUnavailable title="Calendar returns unavailable" state={calendar.state ?? "UNAVAILABLE"} reason={calendar.reason} detail={calendar.detail} />
            )}
          </Panel>

          <Panel as="section" className="mb-4" aria-label="Benchmark-relative performance" title="Benchmark-relative performance"
            actions={<SectionBadge state={benchmark.state ?? "UNAVAILABLE"} />}
            description="Tracking error, information ratio, beta, correlation, alpha and capture against a benchmark aligned period by period.">
            {benchmark.state === "COMPLETE" || benchmark.state === "PARTIAL" ? <BenchmarkPanel benchmark={benchmark} />
              : <SectionUnavailable title="Benchmark-relative metrics unavailable" state={benchmark.state ?? "UNAVAILABLE"} reason={benchmark.reason} />}
          </Panel>

          <Panel as="section" aria-label="Assumptions, definitions and evidence" title="Assumptions, definitions and evidence">
            <ul className="m-0 mb-3 list-disc pl-4 text-xs text-fg-muted" data-testid="limitations">{view.limitations.map((text) => <li key={text}>{text}</li>)}</ul>
            <div className="grid gap-2">
              <TechnicalDetails summary="Metric definitions and formulas">
                <MetricDefinitions definitions={view.definitions} />
              </TechnicalDetails>
              <TechnicalDetails summary="Calculation identity, reconciliation and quantisation">
                <dl className="xv-details-list">
                  <div><dt>Bar timeline</dt><dd className="num block">{view.bar_calendar.state}{view.bar_calendar.reason ? ` — ${view.bar_calendar.reason}` : ""}</dd></div>
                  <div><dt>Input quantisation</dt><dd className="num block">returns rounded {view.input_quantization.rounding} to {view.input_quantization.decimals} decimals; largest difference {view.input_quantization.max_abs_difference}</dd></div>
                  <div><dt>Equity evidence</dt><dd className="num block">{view.equity_evidence_id} · {view.equity_content_hash}</dd></div>
                  <div><dt>Trade ledger</dt><dd className="num block">{view.ledger_id}</dd></div>
                  {([["Drawdown", drawdown], ["Rolling", rolling], ["Calendar", calendar], ["Benchmark", benchmark]] as const).map(([name, section]) => (
                    <div key={name}><dt>{name} module</dt><dd className="num block">{section.calculation_version ?? "not computed"}{section.result_hash ? ` · result ${section.result_hash}` : ""}</dd></div>
                  ))}
                </dl>
              </TechnicalDetails>
            </div>
          </Panel>
        </>
      )}
    </div>
  );
}

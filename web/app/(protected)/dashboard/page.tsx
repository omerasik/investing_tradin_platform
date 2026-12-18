import React from "react";
import Link from "next/link";
import {
  getAllDashboardEvidence,
  getChartSeriesCatalog,
  getAllHistoricalDatasets,
  stateText,
  utc,
  type DiscoveryPage,
} from "../../lib/data-access";
import type { EvidenceResult } from "../../operator-contracts";
import { EvidenceMeta } from "../../components/evidence-meta";
import { StatusBadge } from "../../components/status-badge";
import { ResearchStatusBadge } from "../../components/research-status-badge";
import { EVIDENCE_CLASS_LABEL, evidenceClass } from "../../lib/evidence-class";
import { PageHeader } from "../../components/page-header";
import { MarketOverview } from "../../components/market-overview";
import { overviewRows } from "../../lib/terminal-overview";
import { isSyntheticTerminalFixture } from "../../dashboard-config";
import { syntheticSeriesPredicate } from "../../lib/series-evidence";
import { Panel, StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { DomainEvidenceDisclosure } from "../../components/domain-evidence-disclosure";
import { StatusPill } from "../../components/ui/badge";
import { needsAttention, statusMeaning } from "../../lib/status-language";

const QUICK_LINKS = [
  { href: "/chart", label: "Market Chart", hint: "Historical bars and coverage" },
  { href: "/terminal", label: "Research Terminal", hint: "Evidence and readiness" },
  { href: "/strategy-lab", label: "Strategy Lab", hint: "Studies and reruns" },
  { href: "/evidence", label: "Evidence & data", hint: "Datasets and provenance" },
] as const;

const DOMAIN_SECTIONS: readonly (readonly [string, string])[] = [
  ["command", "Command"], ["data-sources", "Sources"], ["data-health", "Data health"], ["instrument", "Instruments"],
  ["features", "Features"], ["signals", "Signals"], ["strategy", "Strategies"], ["backtest", "Backtests"],
  ["risk", "Risk"], ["scorecard", "Scorecard"], ["regime", "Regimes"], ["portfolio", "Construction"],
  ["investment", "Investments"], ["news", "News"], ["paper-oms", "Paper OMS"], ["operations", "Operations"], ["audit", "Audit"],
];

export const dynamic = "force-dynamic";

export default async function DashboardPage() {
  const data = await getAllDashboardEvidence();
  const [overviewCatalog, overviewDatasets] = await Promise.all([
    getChartSeriesCatalog(data.ctx),
    getAllHistoricalDatasets(data.ctx),
  ]);
  const overview = overviewRows(
    overviewCatalog.state === "AVAILABLE" ? overviewCatalog.value.items : [],
    overviewDatasets.state === "AVAILABLE" ? overviewDatasets.value.items : [],
    data.ctx.evidenceTime,
    syntheticSeriesPredicate(
      overviewDatasets.state === "AVAILABLE" ? overviewDatasets.value.items : [], isSyntheticTerminalFixture(),
    ),
  );
  const {
    command,
    dataHealth,
    cadence,
    strategy,
    experiment,
    thesis,
    portfolio,
    alerts,
    paperOrder,
    reconciliation,
    instruments,
    strategies,
    experiments,
    investmentTheses,
    investmentPortfolios,
    paperOrders,
    feature,
    featureMaterializations,
    signals,
    risk,
    scorecard,
    regime,
    construction,
    news,
    sre,
    auditEvents,
  } = data;

  const health = dataHealth.state === "AVAILABLE" ? dataHealth.value : undefined;
  const schedule = cadence.state === "AVAILABLE" ? cadence.value[0] : undefined;
  const strategyCard = strategy.state === "AVAILABLE" ? strategy.value : undefined;
  const backtest = experiment.state === "AVAILABLE" ? experiment.value : undefined;
  const investment = thesis.state === "AVAILABLE" ? thesis.value : undefined;
  const investmentPortfolio = portfolio.state === "AVAILABLE" ? portfolio.value : undefined;
  const order = paperOrder.state === "AVAILABLE" ? paperOrder.value : undefined;
  const account = reconciliation.state === "AVAILABLE" ? reconciliation.value : undefined;
  const commandEvidence = command.state === "AVAILABLE" ? command.value : undefined;
  const alertRows = alerts.state === "AVAILABLE" ? alerts.value : undefined;
  const featureDefinition = feature.state === "AVAILABLE" ? feature.value : undefined;
  const materializations = featureMaterializations.state === "AVAILABLE" ? featureMaterializations.value : undefined;
  const signalEvidence = signals.state === "AVAILABLE" ? signals.value : undefined;
  const riskEvidence = risk.state === "AVAILABLE" ? risk.value : undefined;
  const scorecardEvidence = scorecard.state === "AVAILABLE" ? scorecard.value : undefined;
  const regimeEvidence = regime.state === "AVAILABLE" ? regime.value : undefined;
  const constructionEvidence = construction.state === "AVAILABLE" ? construction.value : undefined;
  const newsEvidence = news.state === "AVAILABLE" ? news.value : undefined;
  const sreEvidence = sre.state === "AVAILABLE" ? sre.value : undefined;
  const latestAuditEvent = auditEvents.state === "AVAILABLE" ? auditEvents.value.items[0] : undefined;

  const instrumentRows = instruments.state === "AVAILABLE" ? instruments.value.items : [];
  const strategyRows = strategies.state === "AVAILABLE" ? strategies.value.items : [];
  const experimentRows = experiments.state === "AVAILABLE" ? experiments.value.items : [];
  const thesisRows = investmentTheses.state === "AVAILABLE" ? investmentTheses.value.items : [];
  const investmentPortfolioRows = investmentPortfolios.state === "AVAILABLE" ? investmentPortfolios.value.items : [];
  const paperOrderRows = paperOrders.state === "AVAILABLE" ? paperOrders.value.items : [];

  const commandStatus = (id: string) => commandEvidence?.states.find((item) => item.id === id)?.status;
  const capabilityRows: { area: string; state: string; value?: string; detail: React.ReactNode; href: string; linkText: string }[] = [
    { area: "Platform", state: commandEvidence ? "AVAILABLE" : command.state, value: commandEvidence?.platform_mode,
      detail: "Live trading: DISABLED", href: "#command", linkText: "View platform evidence" },
    { area: "Data", state: commandStatus("features") ?? (health ? (health.healthy ? "AVAILABLE" : "BLOCKED") : dataHealth.state),
      detail: "Provider, Data Health, dataset and feature state", href: "/features", linkText: "View feature evidence" },
    { area: "Research", state: commandStatus("scorecard") ?? scorecard.state,
      detail: scorecardEvidence ? <ResearchStatusBadge classification={scorecardEvidence.evidence_classification} /> : "Eligibility evidence unavailable",
      href: "/scorecards", linkText: "View scorecard evidence" },
    { area: "Portfolio", state: commandStatus("portfolio-construction") ?? construction.state,
      detail: constructionEvidence
        ? `${constructionEvidence.sleeves.filter((item) => item.rejected).length} rejected; ${
            constructionEvidence.sleeves.filter((item) => item.adjustment_reasons.length).length} reduced`
        : "Construction review unavailable",
      href: "/portfolio", linkText: "View construction evidence" },
    { area: "Investment", state: investment?.thesis.status ?? thesis.state,
      detail: alertRows ? `${alertRows.length} pending operator alerts` : "Alert evidence unavailable",
      href: "/investments", linkText: "View investment evidence" },
    { area: "News", state: commandStatus("news") ?? newsEvidence?.provider_state ?? news.state,
      detail: "Provider authorization and latest persisted event", href: "/news", linkText: "View event evidence" },
    { area: "Operations", state: commandStatus("operations") ?? sre.state,
      detail: "PostgreSQL, reconciliation, recovery, incidents and kill switches", href: "/operations", linkText: "View SRE evidence" },
  ];
  const kinds = capabilityRows.map((row) => statusMeaning(row.state).kind);
  const tally = {
    ok: kinds.filter((kind) => kind === "ok").length,
    blocked: kinds.filter((kind) => kind === "blocked").length,
    unavailable: kinds.filter((kind) => kind === "unavailable" || kind === "empty").length,
  };
  const attention = capabilityRows.filter((row) => needsAttention(row.state));

  // UX-2 research pipeline: counts only from discovery pages this page already reads. A count is
  // the first page's returned rows ("20+" when more exist); a missing source shows its state, never 0.
  const pageCount = (result: EvidenceResult<DiscoveryPage<unknown>>) =>
    result.state === "AVAILABLE" && result.value.state === "AVAILABLE"
      ? `${result.value.page.returned}${result.value.page.has_more ? "+" : ""}` : null;
  const pageState = (result: EvidenceResult<DiscoveryPage<unknown>>) =>
    result.state === "AVAILABLE" ? result.value.state : result.state;
  const pipelineRows: { stage: string; recorded: React.ReactNode; state: string; href: string; linkText: string }[] = [
    { stage: "Instruments catalogued", recorded: pageCount(instruments), state: pageState(instruments), href: "/instruments", linkText: "Instruments" },
    { stage: "Strategies registered", recorded: pageCount(strategies), state: pageState(strategies), href: "/strategies", linkText: "Strategies" },
    { stage: "Backtest experiments", recorded: pageCount(experiments), state: pageState(experiments), href: "/backtests", linkText: "Backtests" },
    { stage: "Strategy scorecard", state: scorecard.state, href: "/scorecards", linkText: "Scorecards",
      recorded: scorecardEvidence ? <ResearchStatusBadge classification={scorecardEvidence.evidence_classification} /> : null },
    { stage: "Paper orders", recorded: pageCount(paperOrders), state: pageState(paperOrders), href: "/paper", linkText: "Paper trading" },
  ];

  return (
    <>
      <PageHeader
        eyebrow="PRIVATE READ-ONLY OPERATOR WORKSPACE"
        title="Command Center"
        asOfTime={data.ctx.evidenceTime}
      />

      {/* UX-2 financial-first order: markets, then research progress, then platform status, then evidence. */}
      <Panel
        className="mb-4"
        aria-label="Market overview panel"
        title="Market Overview"
        description="Historical research datasets only: no live quotes and no invented prices. Evidence class comes from each sealed dataset; a dataset that cannot be matched stays unverified."
        bodyClassName="p-0"
      >
        <MarketOverview rows={overview} unavailableText={overviewCatalog.state === "AVAILABLE" ? undefined : stateText(overviewCatalog)} />
      </Panel>

      <div className="ui mb-4 grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_320px]">
        <Panel
          aria-label="Research pipeline"
          title="Research pipeline"
          description="Recorded research objects per workflow step. Counts are the first page each authority returns; 20+ means more exist."
          bodyClassName="p-0"
        >
          <div className="table-scroll scroll-thin">
            <table className="wt ui wt-pin">
              <thead>
                <tr><th scope="col">Step</th><th scope="col" className="r">Recorded</th><th scope="col">State</th><th scope="col" className="hidden sm:table-cell"><span className="sr-only">Open</span></th></tr>
              </thead>
              <tbody>
                {pipelineRows.map((row) => (
                  <tr key={row.stage} data-pipeline-step={row.linkText}>
                    <th scope="row" className="whitespace-nowrap font-semibold text-fg">
                      {/* On phones the step name is the link, so State and Recorded fit without a sideways scroll. */}
                      <Link href={row.href} className="text-fg no-underline hover:underline sm:hidden" aria-label={`${row.stage}: ${row.linkText}`}>{row.stage}</Link>
                      <span className="hidden sm:inline">{row.stage}</span>
                    </th>
                    <td className="r num whitespace-nowrap">{row.recorded ?? <span className="text-fg-subtle">Not recorded</span>}</td>
                    <td><StatusPill status={row.state} wrap showCode={false} /></td>
                    <td className="hidden whitespace-nowrap text-right sm:table-cell"><Link href={row.href} className="ui text-xs font-medium text-accent-fg hover:underline">{row.linkText} &rarr;</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </Panel>

        <div className="ui flex min-w-0 flex-col gap-4">
          {attention.length ? (
            <StateNotice tone="warning" title="Needs attention" role="note">
              {attention.map((row) => `${row.area}: ${statusMeaning(row.state).label}`).join(" · ")}
            </StateNotice>
          ) : null}
          <Panel title="Start research" aria-label="Start research" bodyClassName="p-2">
            <ul className="ui m-0 list-none space-y-0.5 p-0">
              {QUICK_LINKS.map((item) => (
                <li key={item.href}>
                  <Link href={item.href} className="ui flex items-baseline justify-between gap-3 rounded-md px-2 py-1.5 text-xs hover:bg-surface-2">
                    <span className="font-medium text-fg">{item.label}</span>
                    <span className="truncate text-2xs text-fg-subtle">{item.hint}</span>
                  </Link>
                </li>
              ))}
            </ul>
          </Panel>
        </div>
      </div>

      {/* Capability status: a compact strip of canonical states; the full table stays one click away. */}
      <Panel
        className="mb-6"
        aria-label="Authoritative command summary"
        title="Platform status"
        description={`${tally.ok} of ${capabilityRows.length} available · ${tally.blocked} awaiting authorization · ${tally.unavailable} unavailable. Recorded states from the command evidence; nothing here is inferred.`}
        bodyClassName="p-3"
      >
        <ul className="ui m-0 grid list-none grid-cols-2 gap-2 p-0 md:grid-cols-4 xl:grid-cols-7" aria-label="Capability states">
          {capabilityRows.map((row) => (
            <li key={row.area} data-area={row.area} className="min-w-0">
              <Link href={row.href} aria-label={`${row.area}: ${statusMeaning(row.state).label} (${statusMeaning(row.state).code}). ${row.linkText}`}
                className="ui flex h-full min-w-0 flex-col gap-1 rounded-md border border-line-subtle px-2.5 py-2 hover:border-line-strong hover:bg-surface-2">
                <span className="text-2xs font-semibold uppercase tracking-wider text-fg-subtle">{row.area}</span>
                <StatusPill status={row.state} wrap className="flex-wrap gap-x-2 gap-y-0.5 text-xs" />
              </Link>
            </li>
          ))}
        </ul>
        <TechnicalDetails summary="Capability details" className="mt-3">
          <div className="table-scroll scroll-thin">
            <table className="wt ui wt-pin">
              <thead>
                <tr><th scope="col">Area</th><th scope="col">State</th><th scope="col">What it covers</th><th scope="col"><span className="sr-only">Evidence</span></th></tr>
              </thead>
              <tbody>
                {capabilityRows.map((row) => (
                  <tr key={row.area}>
                    <th scope="row" className="whitespace-nowrap font-semibold text-fg">{row.area}</th>
                    <td><StatusPill status={row.state} />{row.value ? <code className="num ml-2 text-2xs text-fg-muted">{row.value}</code> : null}</td>
                    <td className="min-w-[220px] text-fg-muted">{row.detail}</td>
                    <td className="whitespace-nowrap text-right"><Link href={row.href} className="ui text-xs font-medium text-accent-fg hover:underline">{row.linkText} &rarr;</Link></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </TechnicalDetails>
      </Panel>

      <DomainEvidenceDisclosure sections={DOMAIN_SECTIONS} count={DOMAIN_SECTIONS.length}>
      <section className="evidence-grid" aria-label="Domain evidence">
        {/* Command Center Evidence */}
        <article id="command" className="panel">
          <h2>
            <span>Command Center Evidence</span>
            <StatusBadge status={commandEvidence ? "AVAILABLE" : command.state} />
          </h2>
          {commandEvidence ? (
            <>
              <dl>
                <dt>Contract version</dt>
                <dd>{commandEvidence.version}</dd>
                <dt>Platform mode</dt>
                <dd>{commandEvidence.platform_mode}</dd>
                <dt>Live trading</dt>
                <dd>{commandEvidence.live_trading_enabled ? "ENABLED" : "DISABLED"}</dd>
                {commandEvidence.states.map((item) => (
                  <div key={item.id} className="display-contents">
                    <dt>{item.id}</dt>
                    <dd>
                      {item.status}: {item.freshness}
                    </dd>
                  </div>
                ))}
              </dl>
              <EvidenceMeta
                source={commandEvidence.source}
                asOf={commandEvidence.as_of}
                version={commandEvidence.version}
                limitations={commandEvidence.limitations}
              />
            </>
          ) : (
            <p className="empty-state">{stateText(command)}</p>
          )}
          <span className="status margin-top-auto">READ ONLY</span>
        </article>

        {/* Data Sources / Providers */}
        <article id="data-sources" className="panel">
          <h2>
            <span>Data Sources / Providers</span>
            <StatusBadge status={health ? "AVAILABLE" : dataHealth.state} />
          </h2>
          <p>Market-data scope, ingestion cadences, and sealed dataset versioning.</p>
          <dl>
            <dt>Market Data Scope</dt>
            <dd><code>PUBLIC MARKET DATA ONLY</code></dd>
            <dt>Authorization State</dt>
            <dd>Public Bybit V5 REST, first-party public capture and the free public archive; no broker, account or order access</dd>
            <dt>Ingestion Cadence</dt>
            <dd>
              {schedule
                ? `${schedule.overdue ? "STALE / OVERDUE" : schedule.due ? "DUE" : "CURRENT"}; last success ${utc(schedule.last_successful_at)}`
                : stateText(cadence)}
            </dd>
          </dl>
          <div className="panel-footer-row">
            <span className="status">READ ONLY</span>
            <Link href="/evidence" className="workspace-link">
              Open Evidence &amp; Data &rarr;
            </Link>
          </div>
        </article>

        {/* Data Health */}
        <article id="data-health" className="panel">
          <h2>
            <span>Data Health &amp; Quality</span>
            <StatusBadge status={health ? (health.healthy ? "AVAILABLE" : "BLOCKED") : dataHealth.state} />
          </h2>
          <p>Non-bypassable data health checks and quality anomaly assessments.</p>
          <dl>
            <dt>Overall Quality</dt>
            <dd>
              {health
                ? health.healthy
                  ? "HEALTHY / PASS"
                  : "BLOCKING / REVIEW REQUIRED"
                : dataHealth.state}
            </dd>
            <dt>Active Failures</dt>
            <dd>{health ? `${health.consecutive_failures} consecutive failures` : "0"}</dd>
            <dt>Quality Invariant</dt>
            <dd>Non-bypassable blocking controls active</dd>
          </dl>
          <div className="panel-footer-row">
            <span className="status">NON-BYPASSABLE</span>
            <Link href="/data-health" className="workspace-link">
              Open Data Health Center &rarr;
            </Link>
          </div>
        </article>

        {/* Instrument Workstation */}
        <article id="instrument" className="panel">
          <h2>
            <span>Instrument Workstation</span>
            <StatusBadge status={instruments.state} />
          </h2>
          <p>
            Canonical, point-in-time instrument discovery. Ambiguous symbols are displayed rather than
            guessed.
          </p>
          {instrumentRows.length ? (
            <table>
              <thead>
                <tr>
                  <th>Instrument</th>
                  <th>Class / venue / lifecycle</th>
                  <th>Validity / dataset</th>
                  <th>Evidence</th>
                </tr>
              </thead>
              <tbody>
                {instrumentRows.map((item) => (
                  <tr key={item.instrument_id}>
                    <td>
                      <strong>{item.canonical_symbol}</strong>
                      <br />
                      <code>{item.instrument_id}</code>
                    </td>
                    <td>
                      {item.asset_class} / {item.venue} / {item.lifecycle_status}
                    </td>
                    <td>
                      {utc(item.valid_from)} / {utc(item.valid_until)}
                      <br />
                      {item.latest_dataset_version ?? "UNAVAILABLE"}
                    </td>
                    <td>
                      {item.synthetic_demo ? "SYNTHETIC / DEMO" : "AUTHORITATIVE"}; mappings{" "}
                      {item.identifier_mapping_count};{" "}
                      {item.ambiguous_mapping ? "AMBIGUOUS — not selected" : "unambiguous"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="empty-state">{stateText(instruments)}</p>
          )}
          <div className="panel-footer-row">
            <span className="status">READ ONLY</span>
            <Link href="/instruments" className="workspace-link">
              Open Instrument Workstation &rarr;
            </Link>
          </div>
        </article>

        {/* Feature Authority */}
        <article id="features" className="panel">
          <h2>
            <span>Feature Authority</span>
            <StatusBadge status={featureDefinition ? "AVAILABLE" : feature.state} />
          </h2>
          <p>
            Feature values are displayed exactly as materialized by the point-in-time PostgreSQL
            authority; the frontend never recomputes them.
          </p>
          {featureDefinition ? (
            <>
              <dl>
                <dt>Definition / version</dt>
                <dd>
                  {featureDefinition.feature_name} / {featureDefinition.semantic_version}
                </dd>
                <dt>Family / status</dt>
                <dd>
                  {featureDefinition.family} / {featureDefinition.status}
                </dd>
                <dt>Required dataset / fields</dt>
                <dd>
                  {featureDefinition.required_dataset_types.join(", ")} /{" "}
                  {featureDefinition.required_fields.join(", ")}
                </dd>
                <dt>Frequency / timestamp semantics / lookback</dt>
                <dd>
                  {featureDefinition.frequency} / {featureDefinition.timestamp_semantics} /{" "}
                  {featureDefinition.lookback}
                </dd>
                <dt>Policies</dt>
                <dd>
                  Missing: {featureDefinition.missing_value_policy}; outlier:{" "}
                  {featureDefinition.outlier_policy}; leakage: {featureDefinition.leakage_policy}
                </dd>
                <dt>Units / calculation</dt>
                <dd>
                  {featureDefinition.units} / {featureDefinition.calculation_version}
                </dd>
              </dl>
              <EvidenceMeta
                source="PostgreSQL Feature Authority"
                asOf={featureDefinition.created_at}
                version={featureDefinition.semantic_version}
              />
            </>
          ) : (
            <p className="empty-state">{stateText(feature)}</p>
          )}
          {materializations?.items.length ? (
            <table>
              <caption>Point-in-time materializations as of {utc(materializations.decision_time)}</caption>
              <thead>
                <tr>
                  <th>Instrument / dataset</th>
                  <th>Event / knowledge / computed</th>
                  <th>Value</th>
                  <th>Quality / provenance</th>
                </tr>
              </thead>
              <tbody>
                {materializations.items.map((item) => (
                  <tr key={item.materialization_id}>
                    <td>
                      {item.instrument}
                      <br />
                      {item.dataset_version}
                    </td>
                    <td>
                      {utc(item.event_time)}
                      <br />
                      {utc(item.knowledge_time)}
                      <br />
                      {utc(item.computed_time)}
                    </td>
                    <td>{item.value ?? "UNAVAILABLE"}</td>
                    <td>
                      {item.quality_state}
                      <br />
                      <code>{item.content_hash}</code>
                      <br />
                      {item.source_manifest.join(", ")}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          ) : (
            <p className="empty-state">
              UNAVAILABLE:{" "}
              {materializations
                ? "no authorized materialization matched this bounded PIT scope; zero was not substituted."
                : stateText(featureMaterializations)}
            </p>
          )}
          <div className="panel-footer-row">
            <span className="status">{materializations?.items.length ? "AVAILABLE" : "UNAVAILABLE"} / READ ONLY</span>
            <Link href="/features" className="workspace-link">
              Open Features Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* Signal Explorer */}
        <article id="signals" className="panel">
          <h2>
            <span>Signal Explorer</span>
            <StatusBadge status={signalEvidence ? "AVAILABLE" : signals.state} />
          </h2>
          <p>
            Point-in-time, reasoned lifecycle evidence only. No control here can create an order,
            activate a strategy, or contact a broker.
          </p>
          {signalEvidence?.items.length ? (
            <>
              <table>
                <caption>Signal lifecycle as of {utc(signalEvidence.as_of)}</caption>
                <thead>
                  <tr>
                    <th>Signal / instrument</th>
                    <th>Status / expiry</th>
                    <th>Strength / confidence / data</th>
                    <th>Reason / explanation</th>
                  </tr>
                </thead>
                <tbody>
                  {signalEvidence.items.map((item) => (
                    <tr key={item.signal_id}>
                      <td>
                        <code>{item.signal_id}</code>
                        <br />
                        {item.instrument}
                        <br />
                        {item.strategy_version} / {item.direction}
                      </td>
                      <td>
                        {item.status} / {item.expiry_state}
                        <br />
                        created {utc(item.created_at)}
                        <br />
                        expires {utc(item.expires_at)}
                      </td>
                      <td>
                        {item.strength} / {item.confidence} / {item.data_quality_score}
                        <br />
                        passed {item.passed_stages.join(", ") || "none"}
                        <br />
                        failed {item.failed_stages.join(", ") || "none"}
                      </td>
                      <td>
                        {item.latest_reason}
                        <br />
                        {item.explanation}
                        <br />
                        Contradicting: {item.contradicting_evidence.join("; ") || "none recorded"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
              {signalEvidence.items.map((item) => (
                <details key={`${item.signal_id}-timeline`} className="provenance">
                  <summary>Lifecycle for {item.signal_id}</summary>
                  <ol>
                    {item.lifecycle.map((event) => (
                      <li key={event.event_id}>
                        {event.from_status} &rarr; {event.to_status} at {utc(event.occurred_at)} by{" "}
                        {event.actor}: {event.reason}; evidence {event.evidence_references.join(", ") || "none"}
                      </li>
                    ))}
                  </ol>
                </details>
              ))}
            </>
          ) : (
            <p className="empty-state">
              {signalEvidence
                ? `${signalEvidence.state}: no signal matched this bounded point-in-time scope.`
                : stateText(signals)}
            </p>
          )}
          <div className="panel-footer-row">
            <span className="status">RESEARCH / PAPER ONLY / READ ONLY / NO AUTOMATIC AUTHORITY</span>
            <Link href="/signals" className="workspace-link">
              Open Signal Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* Strategy Laboratory */}
        <article id="strategy" className="panel">
          <h2>
            <span>Strategy Laboratory</span>
            <StatusBadge status={strategyCard ? "AVAILABLE" : strategy.state} />
          </h2>
          <dl>
            <dt>Current Strategy</dt>
            <dd>
              {strategyCard
                ? `${strategyCard.family} / ${strategyCard.strategy_version} — ${strategyCard.evidence_classification} [${EVIDENCE_CLASS_LABEL[evidenceClass(strategyCard.evidence_classification)]}]`
                : strategyRows.length
                  ? `${strategyRows.length} discovered — ${strategyRows[0].family} (${strategyRows[0].evidence_classification} [${EVIDENCE_CLASS_LABEL[evidenceClass(strategyRows[0].evidence_classification)]}])`
                  : stateText(strategies)}
            </dd>
          </dl>
          <div className="panel-footer-row">
            <span className="status">RESEARCH ONLY / READ ONLY</span>
            <Link href="/strategies" className="workspace-link">
              Open Strategy Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* Backtest / Validation */}
        <article id="backtest" className="panel">
          <h2>
            <span>Backtest / Validation</span>
            <StatusBadge status={backtest ? "AVAILABLE" : experiment.state} />
          </h2>
          <dl>
            <dt>Latest Backtest Status</dt>
            <dd>
              {backtest
                ? `${String(backtest.report.walk_forward_status ?? "UNAVAILABLE")} — total return ${String(backtest.report.total_return ?? "UNAVAILABLE")} — dataset ${backtest.dataset_version}`
                : experimentRows.length
                  ? `${experimentRows.length} discovered — dataset ${experimentRows[0].dataset_version}`
                  : stateText(experiments)}
            </dd>
          </dl>
          <div className="panel-footer-row">
            <span className="status">HISTORICAL / RESEARCH ONLY</span>
            <Link href="/backtests" className="workspace-link">
              Open Backtest Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* Risk Workspace */}
        <article id="risk" className="panel">
          <h2>
            <span>Risk Workspace</span>
            <StatusBadge status={riskEvidence ? "AVAILABLE" : risk.state} />
          </h2>
          <p>
            Immutable policy, decision and reservation evidence only. This workspace cannot evaluate,
            override, release, reserve, submit or cancel anything.
          </p>
          {riskEvidence?.items.length ? (
            <dl>
              <dt>Latest decision</dt>
              <dd>
                <StatusBadge status={riskEvidence.items[0].approved ? "APPROVED" : "REJECTED"} /> &bull;{" "}
                {utc(riskEvidence.items[0].decided_at)}
              </dd>
              <dt>Approved / Rejected (current page)</dt>
              <dd>
                {riskEvidence.items.filter((item) => item.approved).length} approved /{" "}
                {riskEvidence.items.filter((item) => !item.approved).length} rejected
              </dd>
            </dl>
          ) : (
            <p className="empty-state">
              {riskEvidence
                ? `${riskEvidence.state}: no immutable risk decision matched this bounded scope.`
                : stateText(risk)}
            </p>
          )}
          <div className="panel-footer-row">
            <span className="status">READ ONLY / NO RISK OVERRIDE / NO EXECUTION ACTION</span>
            <Link href="/risk" className="workspace-link">
              Open Risk Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* Strategy Scorecard V2 */}
        <article id="scorecard" className="panel">
          <h2>
            <span>Strategy Scorecard V2</span>
            <StatusBadge status={scorecardEvidence ? "AVAILABLE" : scorecard.state} />
          </h2>
          <p>
            No opaque aggregate score is used. Metric evidence state is independent from workspace
            availability.
          </p>
          {scorecardEvidence ? (
            <>
              <p className="warning"><ResearchStatusBadge classification={scorecardEvidence.evidence_classification} /></p>
              <dl>
                <dt>Scorecard / strategy</dt>
                <dd>
                  <code>{scorecardEvidence.scorecard_id}</code> / {scorecardEvidence.strategy_version}
                </dd>
                <dt>Research / dataset / features / costs</dt>
                <dd>
                  {scorecardEvidence.research_run_id} / {scorecardEvidence.dataset_version} /{" "}
                  {scorecardEvidence.feature_versions.join(", ")} / {scorecardEvidence.cost_model_version}
                </dd>
                <dt>Evaluated / knowledge cutoff</dt>
                <dd>
                  {utc(scorecardEvidence.evaluated_at)} / {utc(scorecardEvidence.knowledge_cutoff)}
                </dd>
                <dt>Status / validation package</dt>
                <dd>
                  {scorecardEvidence.status} / {scorecardEvidence.validation_package_id ?? "UNAVAILABLE"}
                </dd>
                <dt>Evidence hash</dt>
                <dd>
                  <code>{scorecardEvidence.content_hash}</code>
                </dd>
              </dl>

              {scorecardEvidence.groups.map((group) => (
                <section key={group.name} aria-labelledby={`scorecard-${group.name}`}>
                  <h3 id={`scorecard-${group.name}`}>{group.name}</h3>
                  {group.metrics.length ? (
                    <table>
                      <thead>
                        <tr>
                          <th>Metric</th>
                          <th>Value / unit</th>
                          <th>Evidence state</th>
                          <th>Reference</th>
                        </tr>
                      </thead>
                      <tbody>
                        {group.metrics.map((metric) => (
                          <tr key={metric.metric_id}>
                            <td>{metric.name}</td>
                            <td>
                              {metric.value ?? "UNAVAILABLE"} {metric.unit}
                            </td>
                            <td>{metric.evidence_state}</td>
                            <td>
                              <code>{metric.evidence_reference}</code>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  ) : (
                    <p className="empty-state">UNAVAILABLE</p>
                  )}
                </section>
              ))}

              <section aria-labelledby="scorecard-complexity">
                <h3 id="scorecard-complexity">COMPLEXITY</h3>
                {scorecardEvidence.complexity_components.map((item) => (
                  <p key={item.component_id}>
                    {item.name}: {item.value ?? "UNAVAILABLE"} ({item.formula_version}) &mdash; {item.rationale}
                  </p>
                ))}
              </section>

              <EvidenceMeta
                source="PostgreSQL Strategy Scorecard V2"
                asOf={scorecardEvidence.evaluated_at}
                version={scorecardEvidence.schema_version}
                limitations={scorecardEvidence.limitations}
              />
            </>
          ) : (
            <p className="empty-state">{stateText(scorecard)}</p>
          )}
          <div className="panel-footer-row">
            <span className="status">RESEARCH EVIDENCE / READ ONLY</span>
            <Link href="/scorecards" className="workspace-link">
              Open Scorecard Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* Regime Workspace */}
        <article id="regime" className="panel">
          <h2>
            <span>Regime Workspace</span>
            <StatusBadge status={regimeEvidence ? "AVAILABLE" : regime.state} />
          </h2>
          <p className="warning">
            REGIME MAY REDUCE OR BLOCK RISK. REGIME CANNOT INCREASE GLOBAL RISK LIMITS.
          </p>
          {regimeEvidence ? (
            <dl>
              <dt>Instrument / status</dt>
              <dd>
                {regimeEvidence.instrument} &bull; <StatusBadge status={regimeEvidence.status} />
              </dd>
              <dt>Dominant regime</dt>
              <dd>
                {regimeEvidence.dimensions.map((item) => `${item.dimension}=${item.hard_label ?? "UNAVAILABLE"}`).join("; ") || "UNAVAILABLE"}
              </dd>
              <dt>Uncertainty summary</dt>
              <dd>
                {regimeEvidence.dimensions.map((item) => `${item.dimension}=${item.uncertainty ?? "UNAVAILABLE"}`).join("; ") || "UNAVAILABLE"}
              </dd>
            </dl>
          ) : (
            <p className="empty-state">{stateText(regime)}</p>
          )}
          <div className="panel-footer-row">
            <span className="status">RESEARCH ONLY / NO RISK-INCREASE CONTROL</span>
            <Link href="/regimes" className="workspace-link">
              Open Regime Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* Portfolio Construction */}
        <article id="portfolio" className="panel">
          <h2>
            <span>Portfolio Construction</span>
            <StatusBadge status={constructionEvidence ? "AVAILABLE" : construction.state} />
          </h2>
          <p>Review-only requested and constrained allocations. This workspace has no apply or execution action.</p>
          {constructionEvidence ? (
            <dl>
              <dt>Status / constructed</dt>
              <dd>
                <StatusBadge status={constructionEvidence.status} /> &bull; {utc(constructionEvidence.constructed_at)}
              </dd>
              <dt>Risk gate</dt>
              <dd>
                <StatusBadge
                  status={constructionEvidence.risk_gate_approved ? "APPROVED" : "BLOCKED"}
                  label={constructionEvidence.risk_gate_approved ? "REVIEW ELIGIBLE" : "BLOCKED"}
                />
              </dd>
            </dl>
          ) : (
            <p className="empty-state">{stateText(construction)}</p>
          )}
          <div className="panel-footer-row">
            <span className="status">REVIEW ONLY / NO EXECUTION ACTION</span>
            <Link href="/portfolio" className="workspace-link">
              Open Portfolio Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* Investment Workspace -- concise summary only; full research terminal is /investments (Module 2B-4). */}
        <article id="investment" className="panel">
          <h2>
            <span>Investment Workspace</span>
            <StatusBadge status={investment ? "AVAILABLE" : thesis.state} />
          </h2>
          <p className="warning">
            NOT A REAL INVESTMENT RECOMMENDATION. REVIEW ONLY. NO BUY / SELL AUTHORITY.
          </p>
          {thesisRows.length ? (
            <dl>
              <dt>Selected thesis / status</dt>
              <dd>
                {investment ? investment.thesis.instrument_id : thesisRows[0].canonical_symbol ?? thesisRows[0].instrument_id}
                {" / "}
                {investment ? investment.thesis.status : thesisRows[0].status}
              </dd>
              <dt>Latest review / classification</dt>
              <dd>
                {investment ? (investment.reviews.at(-1)?.outcome ?? "UNAVAILABLE") : (thesisRows[0].review_state ?? "UNAVAILABLE")}
                {" / "}
                {thesisRows[0].synthetic_demo ? "SYNTHETIC / DEMO" : "RESEARCH"}
              </dd>
            </dl>
          ) : (
            <p className="empty-state">{stateText(investmentTheses)}</p>
          )}

          {investmentPortfolioRows.length ? (
            <dl>
              <dt>Portfolio review status</dt>
              <dd>
                {investmentPortfolioRows[0].portfolio_id} / {investmentPortfolioRows[0].review_status}
              </dd>
            </dl>
          ) : investmentPortfolio ? (
            <dl>
              <dt>Portfolio review status</dt>
              <dd>
                {investmentPortfolio.portfolio_id} /{" "}
                {investmentPortfolio.assessment.approved ? "WITHIN LIMITS" : investmentPortfolio.assessment.reasons.join(", ")}
              </dd>
            </dl>
          ) : (
            <p className="empty-state">{stateText(investmentPortfolios)}</p>
          )}

          <div className="panel-footer-row">
            <span className="status">REVIEW ONLY / NO BUY OR SELL</span>
            <Link href="/investments" className="workspace-link">
              Open Investment Workspace &rarr;
            </Link>
          </div>
        </article>

        {/* News / Event Intelligence -- concise summary only; full revision-chain evidence is /news (Module 2B-4). */}
        <article id="news" className="panel">
          <h2>
            <span>News / Event Intelligence</span>
            <StatusBadge status={newsEvidence?.provider_state ?? news.state} />
          </h2>
          <p className="warning">
            {newsEvidence?.provider_state ?? "EXTERNAL_BLOCKED"} / NOT LIVE NEWS / NO EXTERNAL NEWS PROVIDER AUTHORIZED
          </p>
          {newsEvidence?.items.length ? (
            <dl>
              <dt>Latest persisted event</dt>
              <dd>{newsEvidence.items[0].headline}</dd>
              <dt>Revision / correction-retraction state</dt>
              <dd>
                {newsEvidence.items[0].revision_kind} #{newsEvidence.items[0].revision}
                {newsEvidence.items[0].correction_chain.length
                  ? ` (${newsEvidence.items[0].correction_chain.map((link) => link.relation).join(", ")})`
                  : ""}
              </dd>
            </dl>
          ) : (
            <p className="empty-state">
              {newsEvidence
                ? `${newsEvidence.state}: no persisted event matched this scope.`
                : stateText(news)}
            </p>
          )}
          <div className="panel-footer-row">
            <span className="status">{newsEvidence?.provider_state ?? "EXTERNAL_BLOCKED"} / READ ONLY / NOT LIVE NEWS</span>
            <Link href="/news" className="workspace-link">
              Open News Intelligence &rarr;
            </Link>
          </div>
        </article>

        {/* Paper OMS -- concise summary only; full lifecycle/fills/reconciliation terminal is /paper (Module 2B-5). */}
        <article id="paper-oms" className="panel">
          <h2>
            <span>Paper OMS</span>
            <StatusBadge status={order ? "AVAILABLE" : (paperOrderRows.length ? "AVAILABLE" : paperOrder.state)} />
          </h2>
          <p>PAPER ONLY. NO BROKER CONNECTIVITY. NO LIVE ORDER SUBMISSION.</p>
          {order ?? paperOrderRows[0] ? (
            <dl>
              <dt>Latest paper lifecycle</dt>
              <dd>
                {order ? `${order.instrument_id} / ${order.status}` : `${paperOrderRows[0].canonical_symbol ?? paperOrderRows[0].instrument_id} / ${paperOrderRows[0].lifecycle_status}`}
              </dd>
              <dt>Reconciliation status</dt>
              <dd>
                {account ? (account.complete ? "PAPER ACCOUNT RECONCILED" : "DISCREPANCY") : (paperOrderRows[0]?.reconciliation_state ?? stateText(reconciliation))}
              </dd>
            </dl>
          ) : (
            <p className="empty-state">{stateText(paperOrders)}</p>
          )}
          <div className="panel-footer-row">
            <span className="status">PAPER ONLY / READ ONLY</span>
            <Link href="/paper" className="workspace-link">
              Open Paper OMS &rarr;
            </Link>
          </div>
        </article>

        {/* Operations / SRE -- concise summary only; full dependency/SLO/incident/drill terminal is /operations (Module 2B-5). */}
        <article id="operations" className="panel">
          <h2>
            <span>Operations</span>
            <StatusBadge status={sreEvidence ? "AVAILABLE" : sre.state} />
          </h2>
          <p>TARGET and MEASURED are distinct; candidate targets are never presented as achieved.</p>
          {sreEvidence ? (
            <dl>
              <dt>PostgreSQL</dt>
              <dd><StatusBadge status={sreEvidence.postgres_state} /></dd>
              <dt>Service Health</dt>
              <dd>{sreEvidence.subsystem} / v{sreEvidence.version} / <StatusBadge status={sreEvidence.deployment_status} /></dd>
              <dt>Active Incident Count</dt>
              <dd>{sreEvidence.incidents.filter((item) => item.status !== "RESOLVED").length}</dd>
              <dt>Kill Switch</dt>
              <dd><StatusBadge status={sreEvidence.kill_switch_state} /></dd>
            </dl>
          ) : (
            <p className="empty-state">{stateText(sre)}</p>
          )}
          <div className="panel-footer-row">
            <span className="status">READ ONLY / TARGET &ne; MEASURED</span>
            <Link href="/operations" className="workspace-link">
              Open Operations &rarr;
            </Link>
          </div>
        </article>

        {/* Audit -- concise summary only; full audit-event/alert terminal is /audit (Module 2B-5). */}
        <article id="audit" className="panel">
          <h2>
            <span>Audit</span>
            <StatusBadge status="AVAILABLE" />
          </h2>
          <p>READ ONLY. IMMUTABLE EVIDENCE. NO MUTATION ROUTE EXPOSED BY DASHBOARD.</p>
          <dl>
            <dt>Latest Audit Event</dt>
            <dd>
              {latestAuditEvent ? `${latestAuditEvent.event_type} @ ${utc(latestAuditEvent.occurred_at)}` : (auditEvents.state === "AVAILABLE" ? "EMPTY: no audit events persisted." : stateText(auditEvents))}
            </dd>
            <dt>Active Alert Count</dt>
            <dd>{alertRows ? alertRows.length : stateText(alerts)}</dd>
          </dl>
          <div className="panel-footer-row">
            <span className="status">READ ONLY</span>
            <Link href="/audit" className="workspace-link">
              Open Audit &rarr;
            </Link>
          </div>
        </article>
      </section>
      </DomainEvidenceDisclosure>
    </>
  );
}

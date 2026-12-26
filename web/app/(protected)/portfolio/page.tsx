import Link from "next/link";
import { getPortfolioConstructionRun, getPortfolioConstructionRunDiscovery, getCommandCenterEvidence, getSreEvidence, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, PointList, RecordSection, RecordView, ShareBar, When, chosen, hrefWith } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { PaperRiskStrip } from "../../components/paper-risk-strip";
import { emergencyStop } from "../../lib/emergency-stop";
import { ProvenancePanel } from "../../components/provenance-panel";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { StatusPill } from "../../components/ui/badge";
import { Term } from "../../components/ui/tip";
import { buttonClass } from "../../components/ui/button";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords, statusMeaning } from "../../lib/status-language";
import { formatMultiple, formatPrice, formatShare, trimDecimal } from "../../lib/format-decimal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Portfolio construction");
export const dynamic = "force-dynamic";

const CONSTRAINT_STATE: Record<string, { status: string; label: string }> = {
  SATISFIED: { status: "PASSED", label: "Within the limit" },
  REDUCED: { status: "WARNING", label: "Reduced to fit" },
  BLOCKED: { status: "BLOCKED", label: "Blocked" },
};

const plain = (value: string | null) => (value === null ? null : trimDecimal(value));
const share = (value: string | null) => (value === null ? null : formatShare(value) ?? value);

function gate(approved: boolean) {
  // The gate only decides whether a person may review the result. It is never an approval to trade.
  return <StatusPill status={approved ? "REVIEW_REQUIRED" : "BLOCKED"} label={approved ? "May be reviewed" : "Blocked by the risk gate"} />;
}

export default async function PortfolioPage({ searchParams }: {
  searchParams?: Promise<{ status?: string; policy_version_id?: string; regime_run_id?: string; selected?: string; offset?: string }>;
}) {
  const params = await searchParams;
  const filters = { status: chosen(params?.status), policy_version_id: chosen(params?.policy_version_id), regime_run_id: chosen(params?.regime_run_id) };
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const [command, operations, discovery] = await Promise.all([
    getCommandCenterEvidence(ctx), getSreEvidence(ctx), getPortfolioConstructionRunDiscovery(ctx, { ...filters, limit: 20, offset }),
  ]);
  const platform = operations.state === "AVAILABLE" ? operations.value : undefined;
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.selected || items[0]?.run_id;
  const result = selectedId ? await getPortfolioConstructionRun(ctx, { runId: selectedId }) : undefined;
  const run = result?.state === "AVAILABLE" ? result.value : undefined;
  const filtered = Object.values(filters).some(Boolean);

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Portfolio construction" asOf={ctx.evidenceTime}
        subtitle="How much of the portfolio each strategy would get, which limits reduced it, and why. For review only: nothing here can apply, rebalance or trade." />

      <PaperRiskStrip stop={emergencyStop(command)} riskStatus={platform?.risk_status} />

      <FilterBar resetHref="/portfolio" ariaLabel="Portfolio construction filters" groups={[
        { id: "filter-portfolio-status", name: "status", label: "Status", defaultValue: filters.status ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...["BLOCKED", "REVIEW_REQUIRED"].map((value) => ({ value, label: statusMeaning(value).label }))] },
      ]}>
        {filters.policy_version_id ? <input type="hidden" name="policy_version_id" value={filters.policy_version_id} /> : null}
        {filters.regime_run_id ? <input type="hidden" name="regime_run_id" value={filters.regime_run_id} /> : null}
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title={filters.regime_run_id ? "Runs using one regime" : "Construction runs"} selectedId={selectedId}
          items={items.map((item) => ({
            id: item.run_id,
            href: hrefWith("/portfolio", { ...filters, offset: offset > 0 ? String(offset) : undefined, selected: item.run_id }),
            title: item.policy_version,
            note: <>Volatility {share(item.portfolio_volatility)}, <When value={item.constructed_at} dateOnly /></>,
            aside: <StatusPill status={item.risk_gate_approved ? item.status : "BLOCKED"} className="text-xs" />,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (filtered ? "No run matches these filters." : "No construction run is on record.") : unreadText(discovery)}
          footer={page && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/portfolio"
                searchParams={Object.fromEntries(Object.entries(filters).map(([key, value]) => [key, value ?? ""]))} />
            </div>
          ) : null} />
      }>
        {run ? (
          <RecordView label="Portfolio construction details" title={run.policy_version}
            note={<>Built <When value={run.constructed_at} /> for an account of {formatPrice(run.equity) ?? run.equity}</>}
            badges={<><StatusPill status={run.status} />{gate(run.risk_gate_approved)}</>}
            actions={<Link href={hrefWith("/regimes", { selected: run.regime_run_id })} className={buttonClass({ size: "sm" })}>Market regime used</Link>}>
            <RecordSection title="The whole portfolio">
              <Facts items={[
                { label: "Invested", value: share(run.gross_weight) },
                { label: "Kept as cash", value: share(run.cash_weight) },
                { label: "Net exposure", value: share(run.net_weight) },
                { label: "Expected volatility", value: share(run.portfolio_volatility) },
                { label: "Volatility under stress", value: share(run.stressed_volatility) },
                { label: "Target volatility", value: share(run.target_volatility) },
              ]} />
            </RecordSection>

            <RecordSection title="What each strategy gets">
              <div className="flex flex-col gap-5">
                {run.sleeves.map((sleeve) => {
                  const reasons = [...new Set([...sleeve.rejection_reasons, ...sleeve.adjustment_reasons])];
                  return (
                  <div key={sleeve.sleeve_input_id}>
                    <div className="flex flex-wrap items-baseline justify-between gap-2">
                      <h4 className="ui m-0 text-sm font-semibold">{codeWords(sleeve.strategy_key)}</h4>
                      {sleeve.rejected ? <StatusPill status="REJECTED" label="Left out" /> : null}
                    </div>
                    <div role="group" aria-label={`${codeWords(sleeve.strategy_key)}, asked for and allowed`} className="max-w-2xl">
                      {sleeve.requested_allocation !== null
                        ? <ShareBar label="Asked for" value={sleeve.requested_allocation} text={share(sleeve.requested_allocation)} name={`Asked for ${sleeve.requested_allocation}`} /> : null}
                      <ShareBar label="Allowed" value={sleeve.review_allocation} text={share(sleeve.review_allocation) ?? "None"} name={`Allowed ${sleeve.review_allocation ?? "none"}`} />
                    </div>
                    <p className="ui m-0 mt-1 text-fg-muted">
                      {reasons.length > 0
                        ? <>Why: {reasons.map((reason, index) => (
                          <span key={reason} data-reason={reason} title={reason}>{index > 0 ? ", " : ""}{codeWords(reason).toLowerCase()}</span>
                        ))}.</>
                        : "No reason for a change is recorded."}
                    </p>
                    <TechnicalDetails summary="Inputs behind this" className="mt-2">
                      <Facts items={[
                        { label: "Amount", value: formatPrice(sleeve.effective_notional) },
                        { label: "Risk budget", value: share(sleeve.risk_budget) },
                        { label: "Drawdown", value: share(sleeve.drawdown) },
                        { label: "Capacity weight (0 to 1)", value: plain(sleeve.capacity_weight) },
                        { label: "Liquidity score (0 to 1)", value: plain(sleeve.liquidity_score) },
                        { label: "Regime multiplier now", value: formatMultiple(sleeve.regime_current_multiplier) },
                        { label: "Regime multiplier proposed", value: formatMultiple(sleeve.regime_proposed_multiplier) },
                        { label: "Marginal risk", value: plain(sleeve.marginal_risk) },
                        { label: "Component risk", value: plain(sleeve.component_risk) },
                      ]} />
                    </TechnicalDetails>
                  </div>
                  );
                })}
                {run.sleeves.length === 0 ? <Missing>No strategy is recorded in this run.</Missing> : null}
              </div>
            </RecordSection>

            <RecordSection title="Limits applied">
              {run.constraints.length > 0 ? (
                <DataTable caption="Limits applied" captionHidden className="mb-0">
                  <thead><tr><th scope="col">Limit</th><th scope="col">Result</th><th scope="col" className="text-right">Measured</th><th scope="col" className="text-right">Allowed</th><th scope="col">Reason</th></tr></thead>
                  <tbody>
                    {run.constraints.map((constraint) => (
                      <tr key={constraint.constraint_id}>
                        <td className="font-medium">{codeWords(constraint.name)}</td>
                        <td><StatusPill status={CONSTRAINT_STATE[constraint.state]?.status ?? constraint.state} label={CONSTRAINT_STATE[constraint.state]?.label} /></td>
                        <td className="num text-right">{constraint.observed === null ? <Missing /> : trimDecimal(constraint.observed)}</td>
                        <td className="num text-right">{constraint.limit === null ? <Missing /> : trimDecimal(constraint.limit)}</td>
                        <td>{constraint.reasons.map(codeWords).join(", ") || <Missing />}</td>
                      </tr>
                    ))}
                  </tbody>
                </DataTable>
              ) : <Missing>No limit is recorded for this run.</Missing>}
            </RecordSection>

            <RecordSection title="Separate risk gate" description="Checks the result on its own. Passing means a person may review it. It is never an approval to trade.">
              <div className="mb-2">{gate(run.risk_gate_approved)}</div>
              <PointList items={run.risk_gate_reasons.map(codeWords)} empty="No reason is recorded." />
            </RecordSection>

            <RecordSection title="How sure the risk estimate is" description={<>Based on {run.covariance.observations} observations. Few observations make <Term id="volatility">volatility</Term> estimates unreliable.</>}>
              <Facts items={[
                { label: "Uncertainty", value: share(run.covariance.uncertainty) },
                { label: "Correlation stress added", value: trimDecimal(run.covariance.correlation_stress) },
                { label: "Real provider data", value: run.covariance.provider_backed ? "Yes" : "No" },
                { label: "Source", value: codeWords(run.covariance.source_provider) },
                { label: "Data up to", value: <When value={run.covariance.as_of} /> },
              ]} />
            </RecordSection>

            <RecordSection title="Limits of this result"><PointList items={run.limitations} empty="No limit is recorded." /></RecordSection>

            <div className="flex flex-col gap-2">
              <TechnicalDetails summary="Record identities">
                <Facts items={[
                  { label: "Policy version", value: <code>{run.policy_version_id}</code> },
                  { label: "Regime run", value: <code>{run.regime_run_id}</code> },
                  { label: "Risk estimate version", value: run.covariance.estimation_version },
                  { label: "Dataset hash", value: <code>{run.covariance.dataset_content_hash}</code> },
                  { label: "Evidence class", value: run.covariance.classification },
                  { label: "Source terms", value: run.covariance.source_terms_version },
                ]} />
              </TechnicalDetails>
              <ProvenancePanel source="Portfolio construction (PostgreSQL)" recordId={run.portfolio_construction_run_id} version={run.policy_version}
                datasetVersion={run.covariance.dataset_version} contentHash={run.content_hash} asOf={run.constructed_at} limitations={run.limitations} />
            </div>
          </RecordView>
        ) : (
          <StateNotice title={result ? "This run could not be read" : "Nothing to show"}>
            {result ? unreadText(result) : filtered ? "Change or reset the filters." : "Runs appear here once a portfolio has been constructed from strategy evidence."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}

import Link from "next/link";
import { getScorecardDiscovery, getScorecardEvidence, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, OriginBadge, PointList, RecordSection, RecordView, When, chosen, hrefWith } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { StatusPill } from "../../components/ui/badge";
import { buttonClass } from "../../components/ui/button";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords, statusMeaning } from "../../lib/status-language";
import { formatPercent, trimDecimal } from "../../lib/format-decimal";
import type { ScorecardMetric } from "../../operator-contracts";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Scorecards");
export const dynamic = "force-dynamic";

/** What each recorded group of metrics is meant to answer. */
const GROUPS: Record<string, { title: string; question: string }> = {
  PERFORMANCE: { title: "Performance", question: "What did it earn, before and after costs?" },
  ROBUSTNESS: { title: "Robustness", question: "Does it still hold on data it was not tuned on?" },
  EXECUTION: { title: "Execution", question: "Could its trades really be filled at these prices?" },
  RISK: { title: "Risk", question: "How much could it lose?" },
  DATA_QUALITY: { title: "Data quality", question: "Is the data behind it complete and correct?" },
  SIGNAL_DECAY: { title: "Signal decay", question: "How fast does its edge fade?" },
  COMPLEXITY: { title: "Complexity", question: "Is it more complicated than the result justifies?" },
};

const STATE_LABEL: Record<string, string> = { MEASURED: "Measured", ASSUMED: "Assumed", UNAVAILABLE: "Missing" };

function metricValue(metric: ScorecardMetric): string {
  if (metric.value === null) return "Not recorded";
  if (metric.unit === "fraction") return formatPercent(metric.value) ?? metric.value;
  return `${trimDecimal(metric.value)}${metric.unit && metric.unit !== "ratio" ? ` ${metric.unit}` : ""}`;
}

export default async function ScorecardsPage({ searchParams }: {
  searchParams?: Promise<{ strategy_id?: string; status?: string; selected?: string; offset?: string }>;
}) {
  const params = await searchParams;
  const strategyId = chosen(params?.strategy_id);
  const status = chosen(params?.status);
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const discovery = await getScorecardDiscovery(ctx, { strategy_id: strategyId, status, limit: 20, offset });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.selected || items[0]?.scorecard_id;
  const result = selectedId ? await getScorecardEvidence(ctx, { scorecardId: selectedId }) : undefined;
  const card = result?.state === "AVAILABLE" ? result.value : undefined;
  const metrics = card?.groups.flatMap((group) => group.metrics) ?? [];
  const count = (state: string) => metrics.filter((metric) => metric.evidence_state === state).length;
  const recorded = card?.groups.filter((group) => group.metrics.length > 0) ?? [];
  const empty = card?.groups.filter((group) => group.metrics.length === 0) ?? [];

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Scorecards" asOf={ctx.evidenceTime}
        subtitle="What is measured, what is only assumed and what is still missing for each strategy. There is no overall score, because one number would hide the gaps." />

      <FilterBar resetHref="/scorecards" ariaLabel="Scorecard filters" groups={[
        { id: "filter-scorecard-status", name: "status", label: "Status", defaultValue: status ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...["BLOCKED", "REVIEW_REQUIRED"].map((value) => ({ value, label: statusMeaning(value).label }))] },
      ]}>
        {strategyId ? <input type="hidden" name="strategy_id" value={strategyId} /> : null}
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title={strategyId ? "Scorecards of one strategy" : "Evaluations"} selectedId={selectedId}
          items={items.map((item) => ({
            id: item.scorecard_id,
            href: hrefWith("/scorecards", { strategy_id: strategyId, status, offset: offset > 0 ? String(offset) : undefined, selected: item.scorecard_id }),
            title: item.strategy_version,
            note: <>Evaluated <When value={item.evaluated_at} dateOnly /></>,
            aside: <StatusPill status={item.status} className="text-xs" />,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (status || strategyId ? "No scorecard matches these filters." : "No scorecard is on record.") : unreadText(discovery)}
          footer={page && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/scorecards" searchParams={{ strategy_id: strategyId ?? "", status: status ?? "" }} />
            </div>
          ) : null} />
      }>
        {card ? (
          <RecordView label="Scorecard details" title={card.strategy_version}
            note={<>Evaluated <When value={card.evaluated_at} />, using only what was known on <When value={card.knowledge_cutoff} /></>}
            badges={<><StatusPill status={card.status} /><OriginBadge classification={card.evidence_classification} /></>}
            actions={<Link href={hrefWith("/strategies", { selected: card.strategy_id })} className={buttonClass({ size: "sm" })}>Strategy rules</Link>}>
            <RecordSection title="How complete the evidence is">
              <Facts items={[
                { label: "Measured from data", value: String(count("MEASURED")) },
                { label: "Assumed, not measured", value: String(count("ASSUMED")) },
                { label: "Missing", value: String(count("UNAVAILABLE")) },
                { label: "Groups without any metric", value: `${empty.length} of ${card.groups.length}` },
                { label: "Data health", value: <StatusPill status={card.dataset_health_status} /> },
                { label: "Validation package", value: card.validation_package_id ? "Recorded" : null },
              ]} />
            </RecordSection>

            {recorded.map((group) => {
              const about = GROUPS[group.name];
              return (
                <section key={group.name} aria-label={about?.title ?? codeWords(group.name)} data-metric-group={group.name}>
                  <RecordSection title={about?.title ?? codeWords(group.name)} description={about?.question}>
                    <DataTable caption={`${about?.title ?? codeWords(group.name)} metrics`} captionHidden className="mb-0">
                      <thead><tr><th scope="col">Metric</th><th scope="col" className="text-right">Value</th><th scope="col">Basis</th></tr></thead>
                      <tbody>
                        {group.metrics.map((metric) => (
                          <tr key={metric.metric_id}>
                            <td className="font-medium">{codeWords(metric.name)}</td>
                            <td className="num text-right" title={metric.value === null ? undefined : `${metric.value} ${metric.unit}`}>{metricValue(metric)}</td>
                            <td data-evidence-state={metric.evidence_state} title={metric.evidence_reference}>
                              <StatusPill status={metric.evidence_state} label={STATE_LABEL[metric.evidence_state]} />
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </DataTable>
                  </RecordSection>
                </section>
              );
            })}

            {empty.length > 0 ? (
              <RecordSection title="Not measured yet" description="No metric is recorded for these, so the questions stay open.">
                <dl className="ui m-0 grid gap-x-6 gap-y-2 sm:grid-cols-[9rem_minmax(0,1fr)]">
                  {empty.map((group) => (
                    <div key={group.name} className="contents" data-metric-group={group.name}>
                      <dt className="ui font-medium">{GROUPS[group.name]?.title ?? codeWords(group.name)}</dt>
                      <dd className="ui m-0 -mt-1.5 text-fg-muted sm:mt-0">{GROUPS[group.name]?.question ?? "Not recorded"}</dd>
                    </div>
                  ))}
                </dl>
              </RecordSection>
            ) : null}

            {card.complexity_components.length > 0 ? (
              <RecordSection title="Complexity" description="Reasons to trust the result less. Not part of the performance.">
                <PointList empty="" items={card.complexity_components.map((item) => `${codeWords(item.name)}: ${item.value === null ? "not recorded" : trimDecimal(item.value)}. ${item.rationale}`)} />
              </RecordSection>
            ) : null}

            <RecordSection title="Limits of this scorecard"><PointList items={card.limitations} empty="No limit is recorded." /></RecordSection>

            <div className="flex flex-col gap-2">
              <TechnicalDetails summary="Inputs and references">
                <Facts items={[
                  { label: "Research run", value: <code>{card.research_run_id}</code> },
                  { label: "Dataset", value: card.dataset_version },
                  { label: "Calculated inputs", value: card.feature_versions.join(", ") || null },
                  { label: "Cost model", value: card.cost_model_version },
                  { label: "Validation package", value: card.validation_package_id ? <code>{card.validation_package_id}</code> : null },
                ]} />
              </TechnicalDetails>
              <ProvenancePanel source="Strategy scorecard (PostgreSQL)" recordId={card.scorecard_id} version={card.schema_version}
                datasetVersion={card.dataset_version} contentHash={card.content_hash} asOf={card.evaluated_at} limitations={card.limitations} />
            </div>
          </RecordView>
        ) : (
          <StateNotice title={result ? "This scorecard could not be read" : "Nothing to show"}>
            {result ? unreadText(result) : status || strategyId ? "Change or reset the filters." : "Scorecards appear here once a strategy has been evaluated."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}

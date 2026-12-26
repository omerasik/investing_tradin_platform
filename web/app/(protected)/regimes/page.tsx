import Link from "next/link";
import { getRegimeRun, getRegimeRunDiscovery, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, PointList, RecordSection, RecordView, ShareBar, When, chosen, hrefWith } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StateNotice } from "../../components/ui/panel";
import { StatusPill } from "../../components/ui/badge";
import { Term } from "../../components/ui/tip";
import { buttonClass } from "../../components/ui/button";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords, statusMeaning } from "../../lib/status-language";
import { formatMultiple, formatShare, signOf, subtractDecimal } from "../../lib/format-decimal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Market regimes");
export const dynamic = "force-dynamic";

/** The recorded rule is that a regime only lowers risk. This checks the stored numbers exactly, without rounding. */
function onlyLowersRisk(effect: { current_risk_multiplier: string; proposed_risk_multiplier: string; preapproved_maximum: string }): boolean {
  const room = [effect.current_risk_multiplier, effect.preapproved_maximum].map((limit) => signOf(subtractDecimal(limit, effect.proposed_risk_multiplier)));
  return room.every((sign) => sign === "positive" || sign === "zero");
}

export default async function RegimesPage({ searchParams }: {
  searchParams?: Promise<{ instrument?: string; status?: string; model_version_id?: string; dataset_version?: string; selected?: string; offset?: string }>;
}) {
  const params = await searchParams;
  const filters = {
    instrument: chosen(params?.instrument), status: chosen(params?.status),
    model_version_id: chosen(params?.model_version_id), dataset_version: chosen(params?.dataset_version),
  };
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const discovery = await getRegimeRunDiscovery(ctx, { ...filters, limit: 20, offset });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  const selectedId = params?.selected || items[0]?.run_id;
  const result = selectedId ? await getRegimeRun(ctx, { runId: selectedId }) : undefined;
  const run = result?.state === "AVAILABLE" ? result.value : undefined;
  const filtered = Object.values(filters).some(Boolean);

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Market regimes" asOf={ctx.evidenceTime}
        subtitle={<>What kind of market a model saw on a given day, and how sure it was. A <Term id="regime">regime</Term> may lower or block risk. It can never raise a risk limit.</>} />

      <FilterBar resetHref="/regimes" ariaLabel="Regime filters" groups={[
        { id: "filter-regime-status", name: "status", label: "Status", defaultValue: filters.status ?? "ALL",
          options: [{ label: "All", value: "ALL" }, ...["BLOCKED", "REVIEW_REQUIRED"].map((value) => ({ value, label: statusMeaning(value).label }))] },
      ]}>
        <SearchField id="filter-regime-instrument" name="instrument" defaultValue={filters.instrument ?? ""} placeholder="Exact instrument ID" label="Instrument" />
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Model runs" selectedId={selectedId}
          items={items.map((item) => ({
            id: item.run_id,
            href: hrefWith("/regimes", { ...filters, offset: offset > 0 ? String(offset) : undefined, selected: item.run_id }),
            title: item.instrument,
            note: <>{item.dimension_summary.map((part) => `${codeWords(part.dimension)}: ${part.hard_label ? codeWords(part.hard_label).toLowerCase() : "not recorded"}`).join(", ") || "No result recorded"}, <When value={item.as_of_timestamp} dateOnly /></>,
            aside: <StatusPill status={item.status} className="text-xs" />,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (filtered ? "No run matches these filters." : "No regime run is on record.") : unreadText(discovery)}
          footer={page && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/regimes"
                searchParams={Object.fromEntries(Object.entries(filters).map(([key, value]) => [key, value ?? ""]))} />
            </div>
          ) : null} />
      }>
        {run ? (
          <RecordView label="Regime details" title={run.instrument}
            note={<>Market state on <When value={run.as_of_timestamp} />, model {run.model_version}</>}
            badges={<StatusPill status={run.status} />}
            actions={<Link href={hrefWith("/portfolio", { regime_run_id: run.regime_assessment_id })} className={buttonClass({ size: "sm" })}>Allocations using this run</Link>}>
            {run.dimensions.map((dimension) => (
              <RecordSection key={dimension.observation_id} title={codeWords(dimension.dimension)}
                description={<>{codeWords(dimension.method)} model, {codeWords(dimension.evidence_state).toLowerCase()}. Uncertainty: {dimension.uncertainty === null ? "not recorded" : formatShare(dimension.uncertainty, 0) ?? dimension.uncertainty}.</>}>
                <p className="ui m-0 mb-2 font-medium">{dimension.hard_label ? codeWords(dimension.hard_label) : <Missing>No single state was chosen.</Missing>}</p>
                {dimension.probabilities.length > 0 ? (
                  <div role="group" aria-label={`${codeWords(dimension.dimension)} probability distribution`} className="max-w-2xl">
                    {dimension.probabilities.map((item) => (
                      <ShareBar key={item.state} label={codeWords(item.state)} value={item.probability} name={`${codeWords(item.state)} probability ${item.probability}`}
                        text={formatShare(item.probability, 1) ?? item.probability} />
                    ))}
                  </div>
                ) : <Missing>No probabilities are recorded.</Missing>}
              </RecordSection>
            ))}

            <RecordSection title="Effect on risk" description="1× leaves a strategy's risk unchanged, 0.5× halves it. Nothing here is applied automatically.">
              {run.risk_effects.length > 0 ? (
                <DataTable caption="Effect on risk" captionHidden className="mb-0">
                  <thead><tr><th scope="col">Action</th><th scope="col" className="text-right">Now</th><th scope="col" className="text-right">Proposed</th><th scope="col" className="text-right">Approved maximum</th><th scope="col">Status</th><th scope="col">Reason</th></tr></thead>
                  <tbody>
                    {run.risk_effects.map((effect) => (
                      <tr key={effect.candidate_id} title={`Strategy version ${effect.strategy_version_id}`}>
                        <td className="font-medium">{codeWords(effect.action)}</td>
                        <td className="num text-right" title={effect.current_risk_multiplier}>{formatMultiple(effect.current_risk_multiplier) ?? effect.current_risk_multiplier}</td>
                        <td className="num text-right" title={effect.proposed_risk_multiplier}>{formatMultiple(effect.proposed_risk_multiplier) ?? effect.proposed_risk_multiplier}</td>
                        <td className="num text-right" title={effect.preapproved_maximum}>{formatMultiple(effect.preapproved_maximum) ?? effect.preapproved_maximum}</td>
                        <td>{onlyLowersRisk(effect)
                          ? <StatusPill status={effect.status} />
                          : <span className="badge badge-danger">Breaks the rule: it would raise risk</span>}</td>
                        <td>{effect.reasons.join(", ") || <Missing />}</td>
                      </tr>
                    ))}
                  </tbody>
                </DataTable>
              ) : <Missing>No change of risk was proposed from this run.</Missing>}
            </RecordSection>

            <RecordSection title="Limits of this result"><PointList items={run.limitations} empty="No limit is recorded." /></RecordSection>

            <RecordSection title="When it was known">
              <Facts items={[
                { label: "Describes the market on", value: <When value={run.as_of_timestamp} /> },
                { label: "Known here from", value: <When value={run.knowledge_timestamp} /> },
                { label: "Rule version", value: run.rule_version },
              ]} />
            </RecordSection>

            <ProvenancePanel source="Regime engine (PostgreSQL)" recordId={run.regime_assessment_id} version={run.model_version} datasetVersion={run.dataset_version}
              contentHash={run.evidence_hash} asOf={run.as_of_timestamp}
              limitations={[run.risk_boundary, ...run.dimensions.map((dimension) => `${codeWords(dimension.dimension)} observation hash ${dimension.content_hash}`), ...run.limitations]} />
          </RecordView>
        ) : (
          <StateNotice title={result ? "This run could not be read" : "Nothing to show"}>
            {result ? unreadText(result) : filtered ? "Change or reset the filters." : "Regime runs appear here once a model has been run."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}

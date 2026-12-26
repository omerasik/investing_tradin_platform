import Link from "next/link";
import { getStrategyDiscovery, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { BrowseLayout, BrowseList, Facts, Missing, OriginBadge, PointList, RecordSection, RecordView, When, chosen, hrefWith } from "../../components/browse";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { SearchField } from "../../components/search-field";
import { StateNotice } from "../../components/ui/panel";
import { StatusPill } from "../../components/ui/badge";
import { buttonClass } from "../../components/ui/button";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { codeWords } from "../../lib/status-language";
import { formatShare } from "../../lib/format-decimal";
import { titled } from "../../lib/page-title";

export const generateMetadata = titled("Strategies");
export const dynamic = "force-dynamic";

export default async function StrategiesPage({ searchParams }: {
  searchParams?: Promise<{ family?: string; selected?: string; offset?: string }>;
}) {
  const params = await searchParams;
  const family = chosen(params?.family);
  const offset = Number(params?.offset ?? 0) || 0;

  const ctx = await getWorkspaceContext();
  const discovery = await getStrategyDiscovery(ctx, { family, limit: 20, offset });
  const page = discovery.state === "AVAILABLE" ? discovery.value : undefined;
  const items = page?.items ?? [];
  // One strategy can have several versions, so a version is what the list selects.
  const selected = params?.selected
    ? items.find((item) => item.strategy_version_id === params.selected || item.strategy_id === params.selected)
    : items[0];
  const rules = selected?.definition ?? null;
  const exposure = rules?.maximum_research_exposure;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Strategies" asOf={ctx.evidenceTime}
        subtitle="The rules each strategy recorded before it was tested. Every one is for research only: none can trade." />

      <FilterBar resetHref="/strategies" ariaLabel="Strategy filters">
        <SearchField id="strategy-family-search" name="family" defaultValue={family ?? ""} placeholder="Exact family, such as TREND" label="Family" />
      </FilterBar>

      <BrowseLayout list={
        <BrowseList title="Strategy versions" selectedId={selected?.strategy_version_id}
          items={items.map((item) => ({
            id: item.strategy_version_id,
            href: hrefWith("/strategies", { family, offset: offset > 0 ? String(offset) : undefined, selected: item.strategy_version_id }),
            title: item.version,
            note: <>{codeWords(item.family)}, <When value={item.created_at} dateOnly /></>,
            aside: <OriginBadge classification={item.evidence_classification} />,
          }))}
          empty={discovery.state === "AVAILABLE" || discovery.state === "EMPTY" ? (family ? "No strategy belongs to this family. The name must match exactly." : "No strategy is on record.") : unreadText(discovery)}
          footer={page && (page.page.has_more || offset > 0) ? (
            <div className="px-4 pb-3">
              <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/strategies" searchParams={{ family: family ?? "" }} />
            </div>
          ) : null} />
      }>
        {selected ? (
          <RecordView label="Strategy details" title={selected.version}
            note={<>{codeWords(selected.family)} strategy, recorded <When value={selected.created_at} /></>}
            badges={<><StatusPill status={selected.status} /><OriginBadge classification={selected.evidence_classification} /></>}
            actions={<>
              <Link href={hrefWith("/backtests", { strategy_id: selected.strategy_id })} className={buttonClass({ size: "sm" })}>Backtests</Link>
              <Link href={hrefWith("/scorecards", { strategy_id: selected.strategy_id })} className={buttonClass({ size: "sm" })}>Scorecards</Link>
            </>}>
            <RecordSection title="Why it should work">
              <p className="ui m-0 max-w-[80ch]">{selected.hypothesis}</p>
              {rules?.rationale ? <p className="ui m-0 mt-2 max-w-[80ch] text-fg-muted">{rules.rationale}</p> : null}
            </RecordSection>

            <RecordSection title="Rules">
              {rules ? (
                <dl className="ui m-0 grid gap-x-6 gap-y-3 sm:grid-cols-[9rem_minmax(0,1fr)]">
                  {([
                    ["Enter", rules.entry_logic], ["Exit", rules.exit_logic], ["Stop using it when", rules.invalidation_logic],
                    ["Position size", rules.sizing_policy], ["Most it may hold", exposure ? `${formatShare(exposure) ?? exposure} of capital` : null],
                    ["Holding period", rules.holding_horizon], ["Trades in", rules.universe_requirements.join(", ") || null],
                  ] as const).map(([label, value]) => (
                    <div key={label} className="contents">
                      <dt className="ui text-fg-muted">{label}</dt>
                      <dd className="ui m-0 -mt-2 sm:mt-0">{value ?? <Missing />}</dd>
                    </div>
                  ))}
                </dl>
              ) : <Missing>This version was recorded without its entry, exit and sizing rules.</Missing>}
            </RecordSection>

            <RecordSection title="When it should not work">
              <PointList items={rules?.failure_conditions ?? []} empty="Not recorded. Treat that as an open question, not as proof that it always works." />
            </RecordSection>

            <RecordSection title="What it needs">
              <Facts items={[
                { label: "Data", value: [...selected.dataset_requirements, ...(rules?.required_dataset_type ? [rules.required_dataset_type] : [])].join(", ") || null },
                { label: "Calculated inputs", value: selected.feature_versions.join(", ") || null },
                { label: "Cost model", value: selected.cost_model_version },
                { label: "How much money it can handle", value: rules?.capacity_assumptions ?? null },
                { label: "Parameters", value: Object.entries(rules?.parameters ?? {}).map(([name, value]) => `${name} = ${value}`).join(", ") || null },
              ]} />
            </RecordSection>

            <ProvenancePanel source="Strategy registry (PostgreSQL)" recordId={selected.strategy_version_id} version={selected.version}
              asOf={selected.created_at} limitations={[`Strategy ${selected.strategy_id}`, ...(rules?.limitations ?? [])]} />
          </RecordView>
        ) : (
          <StateNotice title={items.length > 0 ? "That strategy is not on this page of results" : "Nothing to show"}>
            {items.length > 0 ? "Choose a strategy from the list." : family ? "Change or reset the filter." : "Strategies appear here once a research run records them."}
          </StateNotice>
        )}
      </BrowseLayout>
    </div>
  );
}

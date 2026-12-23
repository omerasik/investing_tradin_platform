import React from "react";
import {
  getFeatureDefinition, getFeatureDefinitions, getFeatureMaterializations, getWorkspaceContext, unreadText, type WorkspaceContext,
} from "../../lib/data-access";
import type { FeatureDefinition } from "../../operator-contracts";
import { BrowseLayout, BrowseList, chosen, Facts, hrefWith, Missing, RecordSection, RecordView, When } from "../../components/browse";
import { DataTable } from "../../components/data-table";
import { FilterBar } from "../../components/filter-bar";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { StatusPill } from "../../components/ui/badge";
import { Button } from "../../components/ui/button";
import { StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { Term } from "../../components/ui/tip";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { FEATURE_FAMILIES, familyWords, ruleWords } from "../../lib/data-language";
import { codeWords } from "../../lib/status-language";

export const dynamic = "force-dynamic";

const PAGE_SIZE = 50;
const INPUT = "ui h-9 w-full rounded-md border border-line bg-surface px-2.5 text-sm text-fg";
const QUALITY: Record<string, { label: string; tone: "positive" | "warning" | "negative" }> = {
  VALIDATED: { label: "Passed", tone: "positive" }, DEGRADED: { label: "Usable with care", tone: "warning" }, REJECTED: { label: "Rejected", tone: "negative" },
};

type Scope = { instrument?: string; dataset?: string; time: string };

/** A time typed without a zone is UTC, like every time in this application. */
function utcInstant(value: string | undefined): string | undefined {
  return value && /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$/.test(value) ? `${value}Z` : value;
}

function ScopeForm({ feature, family, scope }: { feature: string; family?: string; scope: Scope }) {
  const fields = [
    { id: "scope-instrument", name: "instrument", label: "Instrument", value: scope.instrument, type: "text" },
    { id: "scope-dataset", name: "dataset_version", label: "Data version", value: scope.dataset, type: "text" },
    { id: "scope-time", name: "decision_time", label: "Known by (UTC)", value: scope.time.slice(0, 19), type: "datetime-local" },
  ];
  return (
    <form method="get" action="/features" aria-label="Choose values" className="mb-3 grid items-end gap-3 sm:grid-cols-2 xl:grid-cols-[1fr_1fr_1fr_auto]">
      <input type="hidden" name="feature_id" value={feature} />
      {family ? <input type="hidden" name="family" value={family} /> : null}
      {fields.map((field) => (
        <div key={field.id} className="flex min-w-0 flex-col gap-1">
          <label htmlFor={field.id} className="ui text-xs text-fg-muted">{field.label}</label>
          <input id={field.id} name={field.name} type={field.type} step={field.type === "text" ? undefined : 1} defaultValue={field.value ?? ""} required autoComplete="off" spellCheck={false} className={INPUT} />
        </div>
      ))}
      <Button type="submit">Show values</Button>
    </form>
  );
}

async function valuesOf(ctx: WorkspaceContext, feature: string, scope: Scope) {
  if (!scope.instrument || !scope.dataset) return <StateNotice title="Choose an instrument and a data version">The values of a feature are stored for each of them separately.</StateNotice>;
  const result = await getFeatureMaterializations(ctx, { feature_id: feature, instrument: scope.instrument, dataset_version: scope.dataset, decision_time: scope.time, limit: 20, offset: 0 });
  if (result.state !== "AVAILABLE") return <StateNotice tone="warning" title="The values could not be read">{unreadText(result)}</StateNotice>;
  const { items, page } = result.value;
  if (!items.length) return <StateNotice title="No value was known by then">Nothing is stored for this instrument, data version and time. No value is filled in.</StateNotice>;
  return (
    <>
      <DataTable caption="Stored values" captionHidden ariaLabel="Stored values" className="mb-0">
        <thead><tr><th scope="col">Time of the data</th><th scope="col" className="r">Value</th><th scope="col">Known since</th><th scope="col">Check</th></tr></thead>
        <tbody>
          {items.map((item) => (
            <tr key={item.materialization_id} title={`Applies from ${item.effective_time}, calculated ${item.computed_time}. Fingerprint ${item.content_hash}${item.source_manifest.length ? `, from ${item.source_manifest.join(", ")}` : ""}`}>
              <th scope="row"><When value={item.event_time} /></th>
              <td className="r num">{item.value ?? <Missing>Not available</Missing>}</td>
              <td><When value={item.knowledge_time} /></td>
              <td><StatusPill status={item.quality_state} {...QUALITY[item.quality_state]} /></td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      {page.has_more ? <p className="ui m-0 mt-2 text-xs text-fg-muted">The newest {items.length} are shown. Choose an earlier time to see older ones.</p> : null}
    </>
  );
}

function FeatureRecord({ feature, children }: { feature: FeatureDefinition; children: React.ReactNode }) {
  return (
    <RecordView label="Selected feature" title={codeWords(feature.feature_name)} note={<>{familyWords(feature.family)}, version {feature.semantic_version}. Recorded as <code>{feature.feature_name}</code>.</>}
      badges={<StatusPill status={feature.status} label={feature.status === "ACTIVE" ? "In use" : undefined} />}>
      <RecordSection title="Values" description={<>Only what was known at the chosen time is shown, so a test cannot <Term id="look-ahead">look ahead</Term>.</>}>{children}</RecordSection>
      <RecordSection title="How it is calculated">
        <Facts items={[
          { label: "Uses", value: feature.required_dataset_types.length ? feature.required_dataset_types.join(", ") : undefined },
          { label: "Looks back", value: `${feature.lookback} ${feature.lookback === 1 ? "period" : "periods"}` },
          { label: "Calculated every", value: feature.frequency },
          { label: "Unit", value: feature.units },
          { label: "If a value is missing", value: ruleWords(feature.missing_value_policy) },
          { label: "If a value is extreme", value: ruleWords(feature.outlier_policy) },
          { label: "Against looking ahead", value: ruleWords(feature.leakage_policy) },
          { label: "Defined", value: <When value={feature.created_at} dateOnly /> },
          ...(feature.retired_at ? [{ label: "Retired", value: <When value={feature.retired_at} dateOnly /> }] : []),
        ]} />
      </RecordSection>
      <TechnicalDetails>
        <dl className="ui m-0 grid gap-1.5">
          {[["Feature", feature.feature_definition_id], ["Fields", feature.required_fields.join(", ") || "none"], ["Calculation", feature.calculation_version], ["Time rule", feature.timestamp_semantics], ["Settings", JSON.stringify(feature.parameters)]].map(([label, value]) => (
            <div key={label} className="flex flex-wrap gap-x-2"><dt className="ui text-fg-subtle">{label}:</dt><dd className="ui m-0 min-w-0 break-all"><code>{value}</code></dd></div>
          ))}
        </dl>
      </TechnicalDetails>
    </RecordView>
  );
}

/** Calculated inputs of the strategies: what each one means and when each value was known. Read-only. */
export default async function FeaturesPage({ searchParams }: {
  searchParams?: Promise<{ family?: string; feature_id?: string; instrument?: string; dataset_version?: string; decision_time?: string; offset?: string }>;
}) {
  const params = (await searchParams) ?? {};
  const family = FEATURE_FAMILIES.find((item) => item.code === params.family)?.code;
  const featureId = chosen(params.feature_id);
  const offset = Math.max(0, Number(params.offset ?? 0) || 0);
  const ctx = await getWorkspaceContext();
  const [result, own] = await Promise.all([
    getFeatureDefinitions(ctx, { family, limit: PAGE_SIZE, offset }),
    featureId || !family ? getFeatureDefinition(ctx, featureId) : undefined,
  ]);
  const page = result.state === "AVAILABLE" ? result.value : undefined;
  // A chosen feature that cannot be read is reported. Another one is never opened in its place.
  const selected = own?.state === "AVAILABLE" ? own.value : featureId ? undefined : page?.items[0];
  const scope: Scope = {
    instrument: chosen(params.instrument) ?? ctx.workspace.featureInstrument,
    dataset: chosen(params.dataset_version) ?? ctx.workspace.featureDatasetVersion,
    time: utcInstant(chosen(params.decision_time)) ?? ctx.workspace.featureDecisionTime ?? ctx.evidenceTime,
  };
  const values = selected ? await valuesOf(ctx, selected.feature_definition_id, scope) : null;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Features" asOf={ctx.evidenceTime}
        subtitle="The numbers strategies calculate from prices and reports, such as a trend or a return. Each value is stored with the time it became known." />
      <FilterBar ariaLabel="Filter features" resetHref="/features" groups={[{
        id: "filter-family", name: "family", label: "Group", defaultValue: family ?? "", options: [{ label: "All groups", value: "" }, ...FEATURE_FAMILIES.map((item) => ({ label: item.label, value: item.code }))],
      }]} />
      <BrowseLayout list={
        <BrowseList title="Features" selectedId={selected?.feature_definition_id}
          items={(page?.items ?? []).map((item) => ({
            id: item.feature_definition_id, title: codeWords(item.feature_name), note: `${familyWords(item.family)}, version ${item.semantic_version}`,
            href: hrefWith("/features", { family, offset: offset ? String(offset) : undefined, feature_id: item.feature_definition_id, instrument: chosen(params.instrument), dataset_version: chosen(params.dataset_version), decision_time: chosen(params.decision_time) }),
            aside: item.retired_at ? "Retired" : undefined,
          }))}
          empty={!page ? unreadText(result) : family ? "No feature in this group is defined yet." : "No feature is defined yet."}
          footer={page && (page.page.has_more || page.page.offset > 0) ? (
            <Pagination limit={page.page.limit} offset={page.page.offset} returned={page.page.returned} hasMore={page.page.has_more} basePath="/features" searchParams={{ family }} />
          ) : undefined} />
      }>
        {selected ? <FeatureRecord feature={selected}><ScopeForm feature={selected.feature_definition_id} family={family} scope={scope} />{values}</FeatureRecord>
          : featureId && own ? <StateNotice tone="warning" title="This feature could not be read">{unreadText(own)} Choose another one from the list.</StateNotice>
            : <StateNotice tone={page ? "neutral" : "warning"} title={page ? "No feature to show" : "The features could not be read"}>{page ? "Choose another group or reset the filter." : unreadText(result)}</StateNotice>}
      </BrowseLayout>
      <ProvenancePanel source="PostgreSQL: feature_definition_versions and feature_materializations" recordId={selected?.feature_definition_id} version="features-v1" asOf={ctx.evidenceTime}
        limitations={["This page never calculates or estimates a value.", "Values stored under the newer record format are not listed here."]} />
    </div>
  );
}

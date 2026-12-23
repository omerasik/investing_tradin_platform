import React from "react";
import Link from "next/link";
import { getEvidenceCatalog, getHistoricalDatasets, getWorkspaceContext, unreadText } from "../../lib/data-access";
import { Missing, OriginBadge, When } from "../../components/browse";
import { DataTable, IdText } from "../../components/data-table";
import { Pagination } from "../../components/pagination";
import { ProvenancePanel } from "../../components/provenance-panel";
import { TimingSourcesTable } from "../../components/timing-sources-table";
import { StatusPill } from "../../components/ui/badge";
import { Panel, StateNotice } from "../../components/ui/panel";
import { Term } from "../../components/ui/tip";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { timingWords } from "../../lib/data-language";

export const dynamic = "force-dynamic";

/** Where prices come from, what their timestamps can prove and which datasets are sealed. Read-only. */
export default async function DataSourcesPage({ searchParams }: { searchParams?: Promise<{ offset?: string; limit?: string }> }) {
  const params = await searchParams;
  const offset = Number(params?.offset ?? 0) || 0;
  const limit = Number(params?.limit ?? 50) || 50;
  const ctx = await getWorkspaceContext();
  const [datasetsResult, catalogResult] = await Promise.all([getHistoricalDatasets(ctx, { limit, offset }), getEvidenceCatalog(ctx)]);
  const datasets = datasetsResult.state === "AVAILABLE" ? datasetsResult.value : undefined;
  const catalog = catalogResult.state === "AVAILABLE" ? catalogResult.value : undefined;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Data sources" asOf={ctx.evidenceTime}
        subtitle="Where the prices come from and which datasets are stored. Only free, public market data is used. No broker account, no paid data and no orders are connected." />

      <div className="flex flex-col gap-5">
        <Panel title="Price sources" description="A test is only honest if it uses a price no earlier than it was known. This is the most that each source can prove; every dataset is still checked on its own.">
          {catalog ? <TimingSourcesTable sources={catalog.timing_sources} /> : <StateNotice tone="warning" title="The sources could not be read">{unreadText(catalogResult)}</StateNotice>}
        </Panel>

        <Panel title={<Term id="sealed-dataset">Sealed datasets</Term>} description="Each one is stored with a fingerprint and never changed. A correction becomes a new version.">
          {datasets?.items.length ? (
            <>
              <DataTable caption="Sealed datasets" captionHidden ariaLabel="Sealed datasets" className="mb-0">
                <thead>
                  <tr>
                    <th scope="col">Dataset</th><th scope="col">Provider</th><th scope="col">Covers</th><th scope="col" className="r">Records</th>
                    <th scope="col">Stored</th><th scope="col">State</th><th scope="col">Origin</th><th scope="col">Fingerprint</th>
                  </tr>
                </thead>
                <tbody>
                  {datasets.items.map((dataset) => (
                    <tr key={dataset.dataset_version_id}>
                      <th scope="row" title={dataset.dataset_version_id}>{dataset.dataset_name}<span className="block text-xs font-normal text-fg-muted">Version {dataset.version}</span></th>
                      <td>{dataset.provider}</td>
                      <td>{dataset.asset_scope}</td>
                      <td className="r num">{dataset.observation_count.toLocaleString("en-US")}</td>
                      <td><When value={dataset.created_at} dateOnly /></td>
                      <td><StatusPill status={dataset.status} label={dataset.status === "SEALED" ? "Sealed" : undefined} tone={dataset.status === "SEALED" ? "positive" : undefined} /></td>
                      <td title={dataset.provenance_reasons.join(", ") || undefined}><OriginBadge classification={dataset.evidence_classification} syntheticFlag={dataset.synthetic_demo} /></td>
                      <td><IdText value={dataset.content_hash} className="content-hash" /></td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
              {datasets.page.has_more || datasets.page.offset > 0 ? (
                <Pagination limit={datasets.page.limit} offset={datasets.page.offset} returned={datasets.page.returned} hasMore={datasets.page.has_more}
                  basePath="/markets" searchParams={{ limit: String(limit) }} />
              ) : null}
            </>
          ) : (
            <StateNotice title={datasets ? "No dataset is stored yet" : "The datasets could not be read"} tone={datasets ? "neutral" : "warning"}>
              {datasets ? "A dataset appears here after prices were downloaded, checked and sealed." : unreadText(datasetsResult)}
            </StateNotice>
          )}
        </Panel>

        <Panel title="Datasets by source" description="How many datasets each source has, with the newest one.">
          {catalog?.historical_sources.length ? (
            <DataTable caption="Datasets by source" captionHidden ariaLabel="Datasets by source" className="mb-0">
              <thead><tr><th scope="col">Source</th><th scope="col">Best proof of time</th><th scope="col" className="r">Datasets</th><th scope="col" className="r">Sealed</th><th scope="col">Newest</th></tr></thead>
              <tbody>
                {catalog.historical_sources.map((item) => (
                  <tr key={item.source_id}>
                    <th scope="row">{item.provider}<span className="block text-xs font-normal text-fg-muted">{item.dataset_name}{item.synthetic_marker ? ", generated" : ""}</span></th>
                    <td title={item.tier_ceiling}>{timingWords(item.tier_ceiling).label}</td>
                    <td className="r num">{item.dataset_count}</td>
                    <td className="r num">{item.sealed_count}</td>
                    <td>{item.latest_created_at ? <When value={item.latest_created_at} dateOnly /> : <Missing />}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          ) : <StateNotice title={catalog ? "No dataset is stored yet" : "The sources could not be read"} tone={catalog ? "neutral" : "warning"}>{catalog ? null : unreadText(catalogResult)}</StateNotice>}
          <p className="ui m-0 mt-3 text-sm text-fg-muted">
            Live recordings and archive files are under <Link href="/evidence" className="text-accent-fg hover:underline">Recordings</Link>. Whether the stored data is good is under <Link href="/data-health" className="text-accent-fg hover:underline">Quality</Link>.
          </p>
        </Panel>
      </div>

      <ProvenancePanel source="PostgreSQL: historical_dataset_versions, and the timing rules in the code" version="market-datasets-v1" asOf={ctx.evidenceTime}
        limitations={[
          "Provider credentials, paid data, broker and account access and orders stay switched off.",
          "The origin says whether data is real or generated. It does not say how good it is.",
        ]} />
    </div>
  );
}

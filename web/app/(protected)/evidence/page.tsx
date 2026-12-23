import React from "react";
import Link from "next/link";
import { getCaptureAvailability, getChartSeriesCatalog, getEvidenceCatalog, getWorkspaceContext, unreadText, type CaptureAvailability } from "../../lib/data-access";
import { Facts, Missing, RecordSection, When } from "../../components/browse";
import { DataTable, IdText } from "../../components/data-table";
import { ProvenancePanel } from "../../components/provenance-panel";
import { Panel, StateNotice, TechnicalDetails } from "../../components/ui/panel";
import { WorkspaceToolbar } from "../../components/workspace-toolbar";
import { captureWords, lagWords, timingWords } from "../../lib/data-language";
import { codeWords } from "../../lib/status-language";

export const dynamic = "force-dynamic";

const count = (value: number) => value.toLocaleString("en-US");
const size = (bytes: number) => bytes >= 1024 ** 3 ? `${(bytes / 1024 ** 3).toFixed(1)} GB` : `${(bytes / 1024 ** 2).toFixed(1)} MB`;

function duration(seconds: number): string {
  if (seconds < 120) return `${seconds.toFixed(1)} s`;
  if (seconds < 7200) return `${(seconds / 60).toFixed(1)} min`;
  return `${(seconds / 3600).toFixed(2)} h`;
}

type CaptureSource = CaptureAvailability["sources"][number];
const PURPOSE: Record<CaptureSource["purpose"], string> = { PRODUCTION: "Main recording", UNIVERSE: "Further instruments", MEASUREMENT: "Measurement" };

function ClockOffset({ sample }: { sample: CaptureSource["latest_clock_offset"] }) {
  if (!sample) return <Missing>Not measured</Missing>;
  const value = sample.offset_estimate_seconds;
  return <span title={`Measured ${sample.sampled_at}`}>{value >= 0 ? "+" : "−"}{Math.abs(value).toFixed(3)} s, ± {sample.offset_bound_seconds.toFixed(3)} s</span>;
}

/** What one recording proves, interval by interval. */
function CaptureDetail({ source }: { source: CaptureSource }) {
  const name = `${source.exchange_symbol}, ${PURPOSE[source.purpose].toLowerCase()}`;
  return (
    <RecordSection title={name}>
      <div className="flex flex-col gap-3">
        {source.windows.length > 0 ? (
          <DataTable caption="Recorded without a break" ariaLabel={`${name}: recorded intervals`} className="mb-0">
            <thead><tr><th scope="col">From (UTC)</th><th scope="col">To (UTC)</th><th scope="col" className="r">Records</th><th scope="col">Why it ended</th></tr></thead>
            <tbody>
              {source.windows.map((window) => (
                <tr key={`${window.session_id}-${window.start_at}`} title={`Session ${window.session_id}`}>
                  <td><When value={window.start_at} /></td><td><When value={window.last_proven_at} /></td><td className="r num">{count(window.record_count)}</td>
                  <td title={window.end_proof}>{captureWords(window.end_proof)}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : <p className="ui m-0 text-fg-muted">No finished file proves any interval yet.</p>}
        {source.gaps.length > 0 ? (
          <DataTable caption="Not covered" ariaLabel={`${name}: gaps`} className="mb-0">
            <thead><tr><th scope="col">From (UTC)</th><th scope="col">To (UTC)</th><th scope="col">Reason</th></tr></thead>
            <tbody>{source.gaps.map((gap) => <tr key={gap.start_at}><td><When value={gap.start_at} /></td><td><When value={gap.end_at} missing="Still open" /></td><td title={gap.detail ?? gap.kind}>{captureWords(gap.kind)}</td></tr>)}</tbody>
          </DataTable>
        ) : null}
        {source.not_finalized.length > 0 ? (
          <TechnicalDetails summary={`${source.not_finalized.length} unfinished ${source.not_finalized.length === 1 ? "file" : "files"}`}>
            <ul className="ui m-0 list-disc pl-4">{source.not_finalized.map((item) => <li key={item.partition}><code>{item.partition}</code>: {item.reasons.join(", ")}</li>)}</ul>
          </TechnicalDetails>
        ) : null}
      </div>
    </RecordSection>
  );
}

/** Live recordings, sealed days, the public trade archive and the stored files. Read-only. */
export default async function RecordingsPage() {
  const lite = process.env.TRADE_PLATFORM_LITE === "1";
  const ctx = await getWorkspaceContext();
  const [catalogResult, captureResult, chartResult] = await Promise.all([
    getEvidenceCatalog(ctx), getCaptureAvailability(ctx), lite ? getChartSeriesCatalog(ctx) : Promise.resolve(undefined),
  ]);
  const windows = chartResult?.state === "AVAILABLE" ? chartResult.value.items.filter((item) => item.window) : [];
  const catalog = catalogResult.state === "AVAILABLE" ? catalogResult.value : undefined;
  const capture = captureResult.state === "AVAILABLE" ? captureResult.value : undefined;
  const noCatalog = <StateNotice tone="warning" title="The catalogue could not be read">{unreadText(catalogResult)}</StateNotice>;

  return (
    <div className="workspace-container">
      <WorkspaceToolbar title="Recordings" asOf={ctx.evidenceTime}
        subtitle="Prices this platform recorded itself while they happened, and the public files it holds. Only a finished file proves that an interval is covered." />

      <div className="flex flex-col gap-5">
        {lite ? (
          <Panel title="Historical sample" aria-label="Lite historical evidence" description="Short periods of past prices, registered with their fingerprints. The original files were not downloaded again.">
            {windows.length ? (
              <DataTable caption="Lite historical windows" captionHidden ariaLabel="Lite historical windows" className="mb-0">
                <thead><tr><th scope="col">Instrument</th><th scope="col">Days (UTC)</th><th scope="col" className="r">Minute bars</th><th scope="col">Best proof of time</th><th scope="col">Fingerprint</th></tr></thead>
                <tbody>{windows.map((item) => (
                  <tr key={item.manifest_hash}>
                    <td><a href={`/chart?symbol=${encodeURIComponent(item.instrument ?? "")}&series=${item.manifest_hash}&tf=1h`}>{item.instrument}</a></td>
                    <td className="whitespace-nowrap">{item.window!.first_utc_day} to {item.window!.last_utc_day}</td>
                    <td className="r num">{count(item.row_count)}</td>
                    <td title={item.tier_ceiling}>{timingWords(item.tier_ceiling).label}</td>
                    <td><code className="break-all text-xs">{item.window!.content_hash}</code></td>
                  </tr>
                ))}</tbody>
              </DataTable>
            ) : <StateNotice tone="warning" title="The sample could not be read" />}
          </Panel>
        ) : null}

        <Panel as="article" title="Live recordings" aria-label="Live recordings" description="A gap is never filled in. Files cannot show whether a recorder is running at this moment.">
          {capture && capture.sources.length > 0 ? (
            <div className="flex flex-col gap-6">
              <DataTable caption="Recorded instruments" captionHidden ariaLabel="Recorded instruments" className="mb-0">
                <thead>
                  <tr>
                    <th scope="col">Instrument</th><th scope="col">Purpose</th><th scope="col" className="r">Time covered</th><th scope="col" className="r">Records</th>
                    <th scope="col" className="r">Gaps</th><th scope="col" className="r">Unfinished files</th><th scope="col">Clock against the exchange</th>
                  </tr>
                </thead>
                <tbody>
                  {capture.sources.map((source) => (
                    <tr key={`${source.archive}-${source.source_id}`}>
                      <th scope="row">{source.exchange_symbol}</th>
                      <td title={source.purpose}>{PURPOSE[source.purpose]}</td>
                      <td className="r num">{duration(source.proven_seconds)}</td>
                      <td className="r num">{count(source.proven_record_count)}</td>
                      <td className="r num">{source.gaps.length}</td>
                      <td className="r num">{source.not_finalized.length}</td>
                      <td className="num"><ClockOffset sample={source.latest_clock_offset} /></td>
                    </tr>
                  ))}
                </tbody>
              </DataTable>
              {capture.sources.filter((source) => source.purpose === "PRODUCTION").map((source) => <CaptureDetail key={source.source_id} source={source} />)}
              <Facts items={[
                { label: "Free disk space", value: capture.disk_free_bytes === null ? null : size(capture.disk_free_bytes) },
                { label: "Files that belong to no approved recording", value: capture.unattributed.length },
              ]} />
            </div>
          ) : (
            <StateNotice title={!capture ? "The recordings could not be read" : capture.state === "AVAILABLE" ? "Nothing is recorded yet" : "No recording archive on this computer"} tone={capture ? "neutral" : "warning"}>
              {!capture ? unreadText(captureResult) : capture.state === "AVAILABLE" ? "The archive is set up and still empty." : capture.limitations.join(" ")}
            </StateNotice>
          )}
        </Panel>

        <Panel as="article" title="Sealed recording days" aria-label="Sealed recording days" description={catalog && catalog.t4_dataset_total > catalog.t4_datasets.length ? `Newest ${catalog.t4_datasets.length} of ${catalog.t4_dataset_total}.` : "Finished recordings with a fingerprint. Their proof is recalculated from the original messages every time they are used."}>
          {!catalog ? noCatalog : catalog.t4_datasets.length > 0 ? (
            <DataTable caption="Sealed recording days" captionHidden ariaLabel="Sealed recording days" className="mb-0">
              <thead><tr><th scope="col">Day (UTC)</th><th scope="col">First arrival</th><th scope="col">Last arrival</th><th scope="col" className="r">Records</th><th scope="col" className="r">Different arrival times</th><th scope="col">Fingerprint</th></tr></thead>
              <tbody>
                {catalog.t4_datasets.map((item) => (
                  <tr key={item.dataset_version_id}>
                    <th scope="row">{item.utc_day}</th>
                    <td><When value={item.first_market_knowledge_at} /></td><td><When value={item.last_market_knowledge_at} /></td>
                    <td className="r num">{count(item.observation_count)}</td><td className="r num">{count(item.distinct_knowledge_time_count)}</td>
                    <td><IdText value={item.content_hash} className="content-hash" /></td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          ) : <p className="ui m-0 text-sm text-fg-muted">No recording day is sealed yet.</p>}
        </Panel>

        <Panel as="article" title="Public trade archive" aria-label="Public trade archive" description="Free files of past trades. Results from them stay provisional until someone states how long after a trade a file is published.">
          {!catalog ? noCatalog : catalog.public_archive_datasets.length > 0 ? (
            <DataTable caption="Public trade archive" captionHidden ariaLabel="Public trade archive" className="mb-0">
              <thead><tr><th scope="col">Instrument</th><th scope="col">Days (UTC)</th><th scope="col" className="r">Files</th><th scope="col" className="r">Trades</th><th scope="col">Publication delay</th></tr></thead>
              <tbody>
                {catalog.public_archive_datasets.map((item) => (
                  <tr key={item.dataset_version_id} title={`Fingerprint ${item.content_hash}`}>
                    <th scope="row">{item.symbol}</th><td className="whitespace-nowrap">{item.first_utc_day} to {item.last_utc_day}</td><td className="r num">{item.file_count}</td>
                    <td className="r num">{count(item.trade_count)}</td><td title={item.publication_lag_slot}>{lagWords(item.publication_lag_slot)}</td>
                  </tr>
                ))}
              </tbody>
            </DataTable>
          ) : <p className="ui m-0 text-sm text-fg-muted">No archive file is catalogued yet.</p>}
        </Panel>

        <Panel as="article" title="Research files" aria-label="Research files" description="Tables prepared for charts and tests, each with a fingerprint.">
          {!catalog ? noCatalog : catalog.research_frames.length > 0 ? (
            <DataTable caption="Research files" captionHidden ariaLabel="Research files" className="mb-0">
              <thead><tr><th scope="col">Kind</th><th scope="col" className="r">Files</th><th scope="col" className="r">Rows</th><th scope="col" className="r">Size</th></tr></thead>
              <tbody>
                {catalog.research_frames.map((item) => (
                  <tr key={item.frame_kind}><th scope="row" title={item.frame_kind}>{codeWords(item.frame_kind)}</th><td className="r num">{count(item.manifest_count)}</td><td className="r num">{count(item.row_count)}</td><td className="r num">{size(item.total_bytes)}</td></tr>
                ))}
              </tbody>
            </DataTable>
          ) : <p className="ui m-0 text-sm text-fg-muted">No research file is catalogued yet.</p>}
        </Panel>
      </div>

      <p className="ui m-0 mt-4 text-sm text-fg-muted">What each source can prove is under <Link href="/markets" className="text-accent-fg hover:underline">Sources</Link>.</p>
      <ProvenancePanel source="evidence_catalog_v1: timing rules, PostgreSQL catalogue and recording archive" version={catalog?.version ?? "evidence-catalog-v1"}
        asOf={catalog?.as_of ?? ctx.evidenceTime} limitations={[...(catalog?.limitations ?? []), ...(capture?.limitations ?? [])]} />
    </div>
  );
}

import React from "react";
import { ShieldCheck } from "lucide-react";
import { utc } from "../lib/data-access";

/** Technical provenance, collapsed by default: identities, hashes, versions and stated limits. */
export function ProvenancePanel({
  source,
  recordId,
  version,
  datasetVersion,
  contentHash,
  asOf,
  limitations = [],
  open = false,
}: {
  source: string;
  recordId?: string;
  version?: string;
  datasetVersion?: string;
  contentHash?: string;
  asOf?: string;
  limitations?: string[];
  open?: boolean;
}) {
  const rows: Array<[string, React.ReactNode]> = [["Source Authority", <strong key="s" className="font-medium text-fg">{source}</strong>]];
  if (recordId) rows.push(["Record ID", <code key="r">{recordId}</code>]);
  if (version) rows.push(["Contract / Schema Version", <code key="v">{version}</code>]);
  if (datasetVersion) rows.push(["Dataset Version", <code key="d">{datasetVersion}</code>]);
  if (contentHash) rows.push(["Cryptographic Hash (SHA-256)", <code key="h" className="content-hash break-all">{contentHash}</code>]);
  if (asOf) rows.push(["Knowledge Timestamp (UTC)", <time key="t" dateTime={asOf}>{utc(asOf)}</time>]);
  return (
    <details className="provenance-panel disclosure ui mt-4 rounded-md border border-line-subtle bg-surface-inset p-0" open={open}>
      <summary className="provenance-summary flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-xs font-medium text-fg-muted hover:text-fg">
        <span className="flex items-center gap-2">
          <svg className="chev size-3.5" viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M6 4l4 4-4 4" stroke="currentColor" strokeWidth="1.6" strokeLinecap="round" strokeLinejoin="round" /></svg>
          <ShieldCheck aria-hidden="true" className="size-3.5 text-fg-subtle" />
          <span className="provenance-title">Authority Provenance &amp; Verification</span>
        </span>
        {asOf && <span className="provenance-asof num font-mono text-2xs text-fg-subtle">As of {utc(asOf)}</span>}
      </summary>
      <div className="provenance-body m-0 border-t border-line-subtle px-3 py-3">
        <dl className="ui m-0 grid grid-cols-1 gap-x-4 gap-y-1.5 text-xs sm:grid-cols-[minmax(160px,auto)_minmax(0,1fr)]">
          {rows.map(([label, value]) => (
            <React.Fragment key={label}>
              <dt className="ui text-fg-subtle">{label}</dt>
              <dd className="ui m-0 min-w-0 break-words text-fg">{value}</dd>
            </React.Fragment>
          ))}
        </dl>
        {limitations.length > 0 && (
          <div className="provenance-limitations">
            <span className="limitations-heading">Authority Limitations:</span>
            <ul>
              {limitations.map((limitation, index) => (
                <li key={index}>{limitation}</li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </details>
  );
}

import React from "react";
import { DataTable } from "./data-table";
import { ResearchStatusBadge } from "./research-status-badge";
import { utc } from "../lib/data-access";
import { PIT_COVERAGE_BANNER, PIT_FAMILIES, type PitEvidenceCoveragePage, type PitFamilyCoverage } from "../lib/pit-evidence-coverage";

const REASON_TEXT: Readonly<Record<string, string>> = {
  STALE_THRESHOLD_NOT_SUPPLIED: "No staleness threshold was supplied, so staleness is not assessed.",
  NO_INSTRUMENT_IN_THE_STORED_EVIDENCE: "No instrument exists in the stored evidence.",
  INSTRUMENTS_UNAVAILABLE: "The instrument list could not be read.",
  INSTRUMENT_ID_REJECTED: "An instrument id was refused and is not listed.",
  NEWS_RIGHTS_TABLE_ABSENT: "The news source-rights table is absent.",
  KNOWLEDGE_TIME_AFTER_AS_OF: "A row known after the as-of time was refused.",
};

function reasonText(code: string): string {
  if (code.endsWith("_READ_FAILED")) return "The read for this family failed.";
  return REASON_TEXT[code] ?? code;
}

const FAMILY_LABEL: Readonly<Record<string, string>> = {
  FUNDAMENTALS_PIT: "Fundamentals (PIT)",
  MACRO_PIT: "Macro (PIT, global)",
  SEC_EDGAR_FILINGS: "SEC EDGAR filings",
  PRICE_CANDLES_DEVELOPMENT: "Price candles (development)",
  NEWS: "News (rights-approved)",
};

export function PitEvidenceCoverageBanner() {
  return <p className="panel" role="note" data-pit-banner><strong>{PIT_COVERAGE_BANNER}</strong></p>;
}

function Cell({ coverage }: { coverage: PitFamilyCoverage }) {
  return (
    <td data-family={coverage.family} data-status={coverage.status} data-staleness={coverage.staleness_assessment}>
      <strong>{coverage.status}</strong>
      <br /><small>Staleness: {coverage.staleness_assessment}</small>
      {coverage.latest_knowledge_time && <><br /><small>Known <time dateTime={coverage.latest_knowledge_time}>{utc(coverage.latest_knowledge_time)}</time></small></>}
      {coverage.latest_effective_time && <><br /><small>Effective <time dateTime={coverage.latest_effective_time}>{utc(coverage.latest_effective_time)}</time></small></>}
      {coverage.status !== "MISSING" && coverage.status !== "UNAVAILABLE" && (
        <><br /><small>{coverage.row_count}{coverage.row_count_capped ? "+ rows (capped)" : " rows"}</small></>
      )}
      <br /><ResearchStatusBadge classification={coverage.evidence_class} />
      {coverage.reasons.length > 0 && <><br /><small>{coverage.reasons.map(reasonText).join(" ")}</small></>}
    </td>
  );
}

/** Read-only per-instrument coverage matrix. Index order is not a preference; PRESENT is not "ready". */
export function PitEvidenceCoverageView({ page }: { page: PitEvidenceCoveragePage }) {
  const thresholds = Object.entries(page.stale_after_seconds);
  return (
    <>
      <section className="panel" aria-label="Coverage identity">
        <dl className="key-value-grid">
          <div><dt>Coverage as of (UTC)</dt><dd><time dateTime={page.as_of}>{utc(page.as_of)}</time></dd></div>
          <div><dt>Content hash</dt><dd><code data-content-hash>{page.content_hash}</code></dd></div>
          <div><dt>Listed</dt><dd>{page.returned} of limit {page.limit}{page.truncated ? " (truncated; more exist)" : ""}</dd></div>
          <div><dt>Row cap per family</dt><dd>{page.row_cap}</dd></div>
          <div><dt>Order</dt><dd>Alphabetical by instrument id, not a preference</dd></div>
          <div>
            <dt>Staleness thresholds</dt>
            <dd data-staleness-thresholds>
              {thresholds.length === 0 ? "None supplied — staleness is UNASSESSED" : thresholds.map(([family, seconds]) => `${family}: ${seconds} s`).join("; ")}
            </dd>
          </div>
        </dl>
        {page.reasons.length > 0 && <ul aria-label="Coverage notes">{page.reasons.map((code) => <li key={code}>{reasonText(code)}</li>)}</ul>}
      </section>

      {page.state === "UNAVAILABLE" || page.instruments.length === 0 ? (
        <section className="panel" aria-label="Coverage matrix" data-pit-state="UNAVAILABLE">
          <p className="empty-state">UNAVAILABLE: no instrument coverage is listed. No evidence is inferred in its place.</p>
        </section>
      ) : (
        <section className="panel" aria-label="Coverage matrix" data-pit-state="AVAILABLE">
          <DataTable caption="Evidence coverage per instrument and family (knowledge time and effective time are separate clocks)" ariaLabel="PIT evidence coverage table">
            <thead>
              <tr>
                <th scope="col">Instrument</th>
                {PIT_FAMILIES.map((family) => <th key={family} scope="col">{FAMILY_LABEL[family]}</th>)}
              </tr>
            </thead>
            <tbody>
              {page.instruments.map((instrument) => (
                <tr key={instrument.instrument_id} data-instrument={instrument.instrument_id}>
                  <th scope="row">{instrument.instrument_id}</th>
                  {instrument.families.map((coverage) => <Cell key={coverage.family} coverage={coverage} />)}
                </tr>
              ))}
            </tbody>
          </DataTable>
        </section>
      )}
    </>
  );
}

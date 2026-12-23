import React from "react";
import { PIT_FAMILIES, type PitEvidenceCoveragePage, type PitFamilyCoverage, type PitStatus } from "../lib/pit-evidence-coverage";
import type { Tone } from "../lib/status-language";
import { Facts, OriginBadge, When } from "./browse";
import { DataTable } from "./data-table";
import { StatusPill } from "./ui/badge";
import { Panel, StateNotice, TechnicalDetails } from "./ui/panel";

const REASON_TEXT: Readonly<Record<string, string>> = {
  STALE_THRESHOLD_NOT_SUPPLIED: "No age limit is set, so nothing is called out of date.",
  NO_INSTRUMENT_IN_THE_STORED_EVIDENCE: "No instrument is stored yet.",
  INSTRUMENTS_UNAVAILABLE: "The list of instruments could not be read.",
  INSTRUMENT_ID_REJECTED: "An instrument with an invalid name is left out.",
  NEWS_RIGHTS_TABLE_ABSENT: "The rights to use news are not recorded.",
  KNOWLEDGE_TIME_AFTER_AS_OF: "A record from after this time is left out.",
};

function reasonText(code: string): string {
  if (code.endsWith("_READ_FAILED")) return "It could not be read.";
  return REASON_TEXT[code] ?? code;
}

const FAMILY_LABEL: Readonly<Record<string, string>> = {
  FUNDAMENTALS_PIT: "Company numbers",
  MACRO_PIT: "Economy, for all",
  SEC_EDGAR_FILINGS: "Filings",
  PRICE_CANDLES_DEVELOPMENT: "Prices",
  NEWS: "News",
};

const STATUS: Readonly<Record<PitStatus, [label: string, tone: Tone]>> = {
  PRESENT: ["Stored", "accent"], STALE: ["Out of date", "warning"], MISSING: ["None stored", "neutral"], UNAVAILABLE: ["Could not be read", "negative"],
};

function Cell({ coverage }: { coverage: PitFamilyCoverage }) {
  const [label, tone] = STATUS[coverage.status];
  const stored = coverage.status === "PRESENT" || coverage.status === "STALE";
  // Without an age limit every cell would repeat the same reason, so it is stated once above the table.
  const reasons = coverage.reasons.filter((code) => code !== "STALE_THRESHOLD_NOT_SUPPLIED");
  return (
    <td data-family={coverage.family} data-status={coverage.status} data-staleness={coverage.staleness_assessment} className="min-w-44 align-top">
      {coverage.status === "MISSING" ? <span className="text-sm text-fg-subtle" title="MISSING">{label}</span> : <StatusPill status={coverage.status} label={label} tone={tone} />}
      {stored ? (
        <div className="mt-1 flex flex-col gap-0.5 text-xs text-fg-muted">
          <span className="num">{coverage.row_count.toLocaleString("en-US")}{coverage.row_count_capped ? " or more" : ""} {coverage.row_count === 1 && !coverage.row_count_capped ? "record" : "records"}</span>
          <span>Newest known <When value={coverage.latest_knowledge_time} /></span>
          {coverage.latest_effective_time ? <span>Newest event <When value={coverage.latest_effective_time} /></span> : null}
          <span className="mt-0.5"><OriginBadge classification={coverage.evidence_class} /></span>
        </div>
      ) : null}
      {reasons.length ? <div className="mt-1 text-xs text-fg-muted" title={reasons.join(", ")}>{reasons.map(reasonText).join(" ")}</div> : null}
    </td>
  );
}

/** What is stored for each instrument. Index order is not a preference, and "stored" does not mean "ready". */
export function PitEvidenceCoverageView({ page }: { page: PitEvidenceCoveragePage }) {
  const limits = Object.entries(page.stale_after_seconds);
  const listed = page.state === "AVAILABLE" && page.instruments.length > 0;
  return (
    <Panel title="Stored data by instrument" aria-label="Coverage matrix" data-pit-state={listed ? "AVAILABLE" : "UNAVAILABLE"}
      description={listed ? `${page.returned} ${page.returned === 1 ? "instrument" : "instruments"} in alphabetical order, not by preference.${page.truncated ? " More are stored than are shown here." : ""}` : undefined}>
      <div className="flex flex-col gap-4">
        {listed ? (
          <DataTable caption="Stored data by instrument" captionHidden ariaLabel="Stored data by instrument" className="mb-0">
            <thead><tr><th scope="col">Instrument</th>{PIT_FAMILIES.map((family) => <th key={family} scope="col" title={family}>{FAMILY_LABEL[family]}</th>)}</tr></thead>
            <tbody>
              {page.instruments.map((instrument) => (
                <tr key={instrument.instrument_id} data-instrument={instrument.instrument_id}>
                  <th scope="row" className="align-top">{instrument.instrument_id}</th>
                  {instrument.families.map((coverage) => <Cell key={coverage.family} coverage={coverage} />)}
                </tr>
              ))}
            </tbody>
          </DataTable>
        ) : <StateNotice title="No instrument is listed">Nothing is assumed in its place. {page.reasons.map(reasonText).join(" ")}</StateNotice>}
        <Facts items={[
          { label: "Read for", value: <When value={page.as_of} /> },
          { label: "Out of date after", value: <span data-staleness-thresholds>{limits.length === 0 ? "No age limit is set, so age is not judged" : limits.map(([family, seconds]) => `${FAMILY_LABEL[family]}: ${seconds} s`).join(", ")}</span> },
          { label: "Counted up to", value: `${page.row_cap.toLocaleString("en-US")} records for each kind` },
        ]} />
        {listed && page.reasons.length ? <ul aria-label="Notes" className="ui m-0 list-disc pl-4 text-sm text-fg-muted">{page.reasons.map((code) => <li key={code} title={code}>{reasonText(code)}</li>)}</ul> : null}
        <TechnicalDetails summary="Record details">
          <p className="ui m-0">Fingerprint <code data-content-hash className="break-all">{page.content_hash}</code></p>
        </TechnicalDetails>
      </div>
    </Panel>
  );
}

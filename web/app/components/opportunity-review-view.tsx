import React from "react";
import { DataTable } from "./data-table";
import { ResearchStatusBadge } from "./research-status-badge";
import { utc } from "../lib/data-access";
import { EVIDENCE_CLASS_BADGE, EVIDENCE_CLASS_LABEL, combinedEvidenceClass } from "../lib/evidence-class";
import {
  OPPORTUNITY_REVIEW_BANNER,
  missingEvidenceChip,
  type OpportunityReviewItem,
  type OpportunityReviewPage,
} from "../lib/opportunity-review";

const REASON_TEXT: Readonly<Record<string, string>> = {
  NO_CANDIDATE_OR_SIGNAL_IN_THE_STORED_EVIDENCE: "No candidate or signal exists in the stored evidence.",
  CANDIDATE_LIFECYCLES_UNAVAILABLE: "Candidate lifecycles could not be read.",
  LIVE_SIGNALS_UNAVAILABLE: "Stored signals could not be read.",
  WATCHLIST_UNAVAILABLE: "The research watch list could not be read.",
  CYCLE_UNAVAILABLE: "The research cycle could not be read.",
  NO_ACTIVE_WATCHLIST: "No active owner-approved watch list exists.",
  CANDIDATE_LIFECYCLE_NOT_LOADED: "No candidate lifecycle is loaded for this item.",
  NO_LIVE_SIGNAL_LOADED_FOR_ITEM: "No stored signal is loaded for this item.",
  SOURCE_READ_FAILED: "A source read failed.",
};

function reasonText(code: string): string {
  return REASON_TEXT[code] ?? code;
}

export function OpportunityReviewBanner() {
  return <p className="panel" role="note" data-opportunity-banner><strong>{OPPORTUNITY_REVIEW_BANNER}</strong></p>;
}

function MissingChips({ item }: { item: OpportunityReviewItem }) {
  if (item.missing_evidence.length === 0) return <small>None listed</small>;
  return (
    <ul className="chip-list" aria-label={`Missing evidence for ${item.instrument}`}>
      {item.missing_evidence.map((code) => {
        const chip = missingEvidenceChip(code);
        return (
          <li key={code} className="badge badge-warning" data-missing-evidence={code}>
            <strong>{chip.gate ?? "No owner gate"}</strong> <small>{chip.label}</small>
          </li>
        );
      })}
    </ul>
  );
}

/** Read-only review queue: identity, provenance and missing evidence only. Index order is not a preference. */
export function OpportunityReviewView({ page }: { page: OpportunityReviewPage }) {
  const pageClass = combinedEvidenceClass(page.items.map((item) => item.evidence_class));
  return (
    <>
      <section className="panel" aria-label="Review queue identity">
        <dl className="key-value-grid">
          <div><dt>Queue as of (UTC)</dt><dd><time dateTime={page.as_of}>{utc(page.as_of)}</time></dd></div>
          <div><dt>Content hash</dt><dd><code data-content-hash>{page.content_hash}</code></dd></div>
          <div><dt>Authority</dt><dd><span className="badge badge-unavailable" data-authority="NOT_VALIDATED">NOT_VALIDATED</span></dd></div>
          <div>
            <dt>Evidence class</dt>
            <dd>{pageClass ? <span className={EVIDENCE_CLASS_BADGE[pageClass]} data-evidence-class={pageClass}><strong>{EVIDENCE_CLASS_LABEL[pageClass]}</strong></span> : "UNAVAILABLE"}</dd>
          </div>
          <div><dt>Listed</dt><dd>{page.returned} of limit {page.limit}{page.truncated ? " (truncated; more exist)" : ""}</dd></div>
          <div><dt>Order</dt><dd>Alphabetical index order, not a preference</dd></div>
        </dl>
        {page.reasons.length > 0 && (
          <ul aria-label="Queue notes">{page.reasons.map((code) => <li key={code}>{reasonText(code)}</li>)}</ul>
        )}
      </section>

      {page.state === "UNAVAILABLE" || page.items.length === 0 ? (
        <section className="panel" aria-label="Review queue items" data-opportunity-state="UNAVAILABLE">
          <p className="empty-state">UNAVAILABLE: nothing is listed for review. No evidence is inferred in its place.</p>
        </section>
      ) : (
        <section className="panel" aria-label="Review queue items" data-opportunity-state="AVAILABLE">
          <DataTable caption="Items still lacking evidence, in index order" ariaLabel="Review queue table">
            <thead>
              <tr>
                <th scope="col">Instrument</th>
                <th scope="col">Evidence class</th>
                <th scope="col">Authority</th>
                <th scope="col">Missing evidence and owner gate</th>
                <th scope="col">Watch list</th>
                <th scope="col">Notes</th>
              </tr>
            </thead>
            <tbody>
              {page.items.map((item) => (
                <tr key={`${item.instrument}:${item.study_id}:${item.trial_id}`} data-instrument={item.instrument}>
                  <th scope="row">
                    {item.instrument}
                    <br /><small><code>{item.study_id}</code></small>
                    <br /><small><code>{item.trial_id}</code></small>
                  </th>
                  <td><ResearchStatusBadge classification={item.evidence_class} /></td>
                  <td><span className="badge badge-unavailable">{item.authority}</span></td>
                  <td>
                    <MissingChips item={item} />
                    {item.owner_gates.length > 0 && <small>Open owner gates: {item.owner_gates.join(", ")}</small>}
                  </td>
                  <td><small>{item.watchlist_status === "APPROVED_ACTIVE" ? "In the active approved list" : "Not in the active approved list"}</small></td>
                  <td>
                    <small>
                      {item.lifecycle_stage ? `Stage ${item.lifecycle_stage}. ` : "Stage not loaded. "}
                      {item.signal_decided_at ? `Stored signal at ${utc(item.signal_decided_at)}. ` : "No stored signal. "}
                      {item.reasons.map(reasonText).join(" ")}
                    </small>
                  </td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        </section>
      )}
    </>
  );
}

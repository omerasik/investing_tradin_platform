import React from "react";
import { Missing, OriginBadge, When } from "./browse";
import { DataTable } from "./data-table";
import { Panel, StateNotice, TechnicalDetails } from "./ui/panel";
import { codeWords } from "../lib/status-language";
import {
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
  return REASON_TEXT[code] ?? codeWords(code);
}

function MissingList({ item }: { item: OpportunityReviewItem }) {
  if (item.missing_evidence.length === 0) return <Missing>None listed</Missing>;
  return (
    <ul className="ui m-0 flex list-none flex-col gap-1 p-0" aria-label={`Missing evidence for ${item.instrument}`}>
      {item.missing_evidence.map((code) => {
        const chip = missingEvidenceChip(code);
        return (
          <li key={code} className="ui flex items-baseline gap-2" data-missing-evidence={code}>
            <span>{chip.label}</span>
            {chip.gate ? <span className="whitespace-nowrap text-xs text-fg-muted" title="The owner decision that closes this gap">decision {chip.gate}</span> : null}
          </li>
        );
      })}
    </ul>
  );
}

/** Read-only review queue: what each item still lacks. The order is alphabetical and says nothing about preference. */
export function OpportunityReviewView({ page }: { page: OpportunityReviewPage }) {
  // An empty queue is stated as empty only when every source could be read.
  const unread = page.reasons.some((code) => /UNAVAILABLE|FAILED/.test(code));
  const empty = page.state === "UNAVAILABLE" || page.items.length === 0;
  return (
    <>
      {empty ? (
        <section aria-label="Review queue items" data-opportunity-state="UNAVAILABLE">
          <StateNotice tone={unread ? "warning" : "neutral"} title={unread ? "The queue could not be built" : "Nothing is waiting for review"}>
            {page.reasons.length > 0 ? page.reasons.map((code) => <span key={code} title={code} className="block">{reasonText(code)}</span>) : "Items appear here once a study produces a candidate."}
          </StateNotice>
        </section>
      ) : (
        <Panel aria-label="Review queue items" data-opportunity-state="AVAILABLE" title="Items and what they lack" bodyClassName="p-0"
          description={`${page.returned} listed${page.truncated ? ", and more exist" : ""}. Alphabetical order, not a preference.`}>
          <DataTable caption="Items still lacking evidence" ariaLabel="Review queue table" captionHidden className="mb-0 rounded-none border-0">
            <thead><tr><th scope="col">Instrument</th><th scope="col">Still missing</th><th scope="col">Evidence</th><th scope="col">Watch list</th><th scope="col">Last signal</th></tr></thead>
            <tbody>
              {page.items.map((item) => (
                <tr key={`${item.instrument}:${item.study_id}:${item.trial_id}`} data-instrument={item.instrument} className="[&>*]:!align-top">
                  <th scope="row" title={`Study ${item.study_id}, trial ${item.trial_id}`}>
                    {item.instrument}
                    <span className="block text-xs font-normal text-fg-muted">{item.lifecycle_stage ? `Stage: ${codeWords(item.lifecycle_stage).toLowerCase()}` : "Stage not loaded"}</span>
                  </th>
                  <td className="min-w-64"><MissingList item={item} /></td>
                  <td>
                    <OriginBadge classification={item.evidence_class} />
                    <span className="mt-1 block whitespace-nowrap text-xs text-fg-muted" data-authority={item.authority} title={item.authority}>{codeWords(item.authority)}</span>
                  </td>
                  <td className="whitespace-nowrap">{item.watchlist_status === "APPROVED_ACTIVE" ? "Approved" : <Missing>Not on it</Missing>}</td>
                  <td>{item.signal_decided_at ? <When value={item.signal_decided_at} dateOnly /> : <Missing>None stored</Missing>}</td>
                </tr>
              ))}
            </tbody>
          </DataTable>
        </Panel>
      )}
      <TechnicalDetails summary="Record details" className="mt-4">
        {!empty ? (
          <ul className="m-0 mb-3 list-disc pl-4" aria-label="Item notes">
            {page.items.map((item) => (
              <li key={`${item.instrument}:${item.study_id}:${item.trial_id}`}>{item.instrument}: study <code>{item.study_id}</code>, trial <code>{item.trial_id}</code>. {item.reasons.map(reasonText).join(" ")}</li>
            ))}
          </ul>
        ) : null}
        {!empty && page.reasons.length > 0 ? <ul aria-label="Queue notes" className="m-0 mb-3 list-disc pl-4">{page.reasons.map((code) => <li key={code}>{reasonText(code)}</li>)}</ul> : null}
        <p className="m-0 break-all">Queue as of <When value={page.as_of} />, at most {page.limit} items. Content hash <code data-content-hash>{page.content_hash}</code></p>
      </TechnicalDetails>
    </>
  );
}

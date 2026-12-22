import React from "react";
import { Facts, When } from "./browse";
import { DataTable } from "./data-table";
import { StatusPill } from "./ui/badge";
import { Panel, StateNotice, TechnicalDetails } from "./ui/panel";
import { Term } from "./ui/tip";
import type { CampaignStudy, CampaignSummaryPage } from "../lib/campaign-summary";

const REASON_TEXT: Readonly<Record<string, string>> = {
  NO_STUDIES_SUPPLIED: "No study with a recorded walk-forward report exists.",
  SOURCE_READ_FAILED: "The recorded evidence could not be read.",
  WALK_FORWARD_REPORT_MISSING: "No walk-forward report is recorded for this study.",
  WALK_FORWARD_REPORT_MALFORMED: "The recorded walk-forward report is malformed.",
  WALK_FORWARD_REPORT_HASH_MISMATCH: "The recorded report does not re-derive its hash.",
  WALK_FORWARD_REPORT_STUDY_MISMATCH: "The recorded report names a different study.",
  AUTHORITY_RERUN_MISSING: "No Decimal authority rerun is recorded for this study.",
  AUTHORITY_RERUN_MALFORMED: "The recorded Decimal authority rerun is malformed.",
  DECIMAL_SELECTION_NOT_ESTABLISHED: "The Decimal rerun did not establish the selection.",
  EVALUATION_END_AFTER_HOLDOUT_BOUNDARY: "An evaluation end lies after the untouched holdout boundary.",
  DUPLICATE_STUDY_ID: "The study appears more than once.",
  ROBUSTNESS_INPUT_INVALID: "The robustness input is invalid.",
};

function reasonText(code: string): string {
  return REASON_TEXT[code] ?? code;
}

/** The evidence labels every page of this summary must carry, in reader language. */
const LABEL_TEXT: Readonly<Record<string, string>> = {
  GROSS_NON_PROMOTABLE: "Before costs, cannot be promoted",
  SEARCH_NON_AUTHORITATIVE: "Exploratory search",
  RESEARCH_ONLY: "Research only",
};

export function CampaignSummaryBanner() {
  return (
    <p className="ui m-0 mb-5 max-w-[90ch] text-sm text-fg-muted" role="note" data-campaign-banner>
      These are counts of recorded tests, before costs. No verdict, no ranking, no p-value and no claim of profit is made from them.
    </p>
  );
}

function StudyDetail({ study }: { study: CampaignStudy }) {
  const name = <code className="break-all">{study.study_id}</code>;
  if (study.status === "UNAVAILABLE") {
    return (
      <Panel title={name} headingLevel={3} aria-label={`Study ${study.study_id}`} data-campaign-study={study.study_id} data-study-status="UNAVAILABLE">
        <StateNotice title="Unavailable" tone="warning">{study.reason_codes.map(reasonText).join(" ")}</StateNotice>
      </Panel>
    );
  }
  const totals = study.interval_totals;
  return (
    <Panel title={name} headingLevel={3} aria-label={`Study ${study.study_id}`} data-campaign-study={study.study_id} data-study-status="AVAILABLE">
      <Facts items={[
        { label: "Variants planned", value: study.planned_trial_count },
        { label: "Different variants chosen", value: study.distinct_selected_trials },
        { label: "Test rounds", value: study.fold_count },
        { label: "Rounds with a choice", value: totals ? `${totals.selected_folds}, of which ${totals.tied_selection_folds} tied` : null },
        { label: "Rounds left out", value: totals?.excluded_folds },
        { label: "Periods removed to avoid overlap", value: totals?.purged_intervals },
        { label: "Periods cut off at the end", value: totals?.censored_intervals },
      ]} />
      <DataTable caption="Test rounds" captionHidden ariaLabel={`Test rounds of study ${study.study_id}`} className="mb-3 mt-4">
        <thead>
          <tr>
            <th scope="col">Round</th><th scope="col">Outcome</th><th scope="col" className="text-right">Learned from</th><th scope="col" className="text-right">Removed</th>
            <th scope="col" className="text-right">Tested on</th><th scope="col" className="text-right">Cut off</th><th scope="col" className="text-right">Usable variants</th><th scope="col">Variant chosen</th>
          </tr>
        </thead>
        <tbody>
          {study.folds.map((fold) => (
            <tr key={fold.fold}>
              <th scope="row" className="num">{fold.fold}</th>
              <td>{fold.status === "SELECTED_ON_TRAIN"
                ? <StatusPill status={fold.status} label={fold.selection_tie ? "Chosen, tied" : "Chosen"} />
                : <StatusPill status={fold.status} label="No usable variant" />}</td>
              <td className="num text-right">{fold.train_intervals}</td>
              <td className="num text-right">{fold.purged_intervals}</td>
              <td className="num text-right">{fold.test_intervals}</td>
              <td className="num text-right">{fold.censored_intervals}</td>
              <td className="num text-right">{fold.eligible_trials} of {fold.eligible_trials + fold.ineligible_trials}</td>
              <td>{fold.selected_trial_content_hash ? <code title={fold.selected_trial_content_hash}>{fold.selected_trial_content_hash.slice(0, 12)}</code> : "None"}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
      <TechnicalDetails summary="Record hashes">
        <Facts items={[
          { label: "Walk-forward report", value: <code className="break-all">{study.walk_forward_report_hash}</code> },
          { label: "Exact recalculation", value: <code className="break-all">{study.authority_rerun_hash}</code> },
        ]} />
      </TechnicalDetails>
    </Panel>
  );
}

/** Read-only campaign tabulation: counts and identities only. No verdict, order of merit or p-value. */
export function CampaignSummaryView({ page }: { page: CampaignSummaryPage }) {
  return (
    <div className="flex flex-col gap-5">
      <Panel title="All studies together" aria-label="Campaign identity">
        <ul className="ui m-0 mb-4 flex list-none flex-wrap gap-2 p-0" aria-label="Evidence labels">
          {page.labels.map((label) => <li key={label} className="badge badge-warning" data-campaign-label={label} title={label}>{LABEL_TEXT[label] ?? label}</li>)}
        </ul>
        <Facts items={[
          { label: "Studies", value: `${page.study_count}${page.truncated ? ` (only the first ${page.limit} are shown)` : ""}` },
          { label: "Variants planned in total", value: <span data-denominator>{page.planned_trial_denominator_sum}{page.study_count === 0 || page.planned_trial_denominator_complete ? "" : " or more: some studies have no readable report"}</span> },
          { label: "Data kept unseen from", value: <When value={page.holdout_boundary_exclusive} /> },
        ]} />
        <p className="ui m-0 mt-3 max-w-[80ch] text-xs text-fg-muted">
          Data after that date is the <Term id="holdout">holdout</Term>. No study may read it. Counting every variant that was tried is what later makes an honest test possible.
        </p>
        {page.reason_codes.length > 0 && (
          <ul aria-label="Campaign notes" className="ui m-0 mt-3 flex list-disc flex-col gap-1 pl-4 text-sm">
            {page.reason_codes.map((entry) => (
              <li key={`${entry.study_id}:${entry.code}`} className="ui">{entry.study_id ? <code className="break-all">{entry.study_id}</code> : "All studies"}: {reasonText(entry.code)}</li>
            ))}
          </ul>
        )}
        <TechnicalDetails summary="Record details" className="mt-4">
          <Facts items={[
            { label: "Read at", value: <When value={page.as_of} /> },
            { label: "Claim", value: page.claim_statement },
            { label: "Content hash", value: <code className="break-all" data-content-hash>{page.content_hash}</code> },
          ]} />
        </TechnicalDetails>
      </Panel>
      {page.studies.length === 0 ? (
        <section aria-label="Campaign studies" data-campaign-state="UNAVAILABLE">
          <StateNotice title="No study to show">No study with a recorded report exists. Nothing is estimated in its place.</StateNotice>
        </section>
      ) : (
        <div aria-label="Campaign studies" role="group" data-campaign-state={page.state} className="flex flex-col gap-5">
          {page.studies.map((study) => <StudyDetail key={study.study_id} study={study} />)}
        </div>
      )}
    </div>
  );
}

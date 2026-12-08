import React from "react";
import { DataTable } from "./data-table";
import { utc } from "../lib/data-access";
import { CAMPAIGN_SUMMARY_BANNER, type CampaignStudy, type CampaignSummaryPage } from "../lib/campaign-summary";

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

export function CampaignSummaryBanner() {
  return <p className="panel" role="note" data-campaign-banner><strong>{CAMPAIGN_SUMMARY_BANNER}</strong></p>;
}

function StudyDetail({ study }: { study: CampaignStudy }) {
  if (study.status === "UNAVAILABLE") {
    return (
      <section className="panel" aria-label={`Study ${study.study_id}`} data-campaign-study={study.study_id} data-study-status="UNAVAILABLE">
        <h3><code>{study.study_id}</code></h3>
        <p className="empty-state">UNAVAILABLE: {study.reason_codes.map(reasonText).join(" ")}</p>
      </section>
    );
  }
  const totals = study.interval_totals;
  return (
    <section className="panel" aria-label={`Study ${study.study_id}`} data-campaign-study={study.study_id} data-study-status="AVAILABLE">
      <h3><code>{study.study_id}</code></h3>
      <dl className="key-value-grid">
        <div><dt>Planned trials (multiple-testing denominator)</dt><dd>{study.planned_trial_count}</dd></div>
        <div><dt>Folds</dt><dd>{study.fold_count}{totals ? ` (${totals.selected_folds} selected, ${totals.excluded_folds} excluded, ${totals.tied_selection_folds} tied)` : ""}</dd></div>
        <div><dt>Distinct selected trials</dt><dd>{study.distinct_selected_trials}</dd></div>
        {totals && <div><dt>Purged / censored intervals</dt><dd>{totals.purged_intervals} / {totals.censored_intervals}</dd></div>}
        <div><dt>Walk-forward report hash</dt><dd><code>{study.walk_forward_report_hash}</code></dd></div>
        <div><dt>Authority rerun hash</dt><dd><code>{study.authority_rerun_hash}</code></dd></div>
      </dl>
      <DataTable caption="Per-fold selection counts (counts only, not a judgement)" ariaLabel={`Folds of study ${study.study_id}`}>
        <thead>
          <tr>
            <th scope="col">Fold</th><th scope="col">Status</th><th scope="col">Train / purged / test / censored</th>
            <th scope="col">Eligible / ineligible trials</th><th scope="col">Selected trial</th><th scope="col">Tie</th>
          </tr>
        </thead>
        <tbody>
          {study.folds.map((fold) => (
            <tr key={fold.fold}>
              <th scope="row">{fold.fold}</th>
              <td>{fold.status}</td>
              <td>{fold.train_intervals} / {fold.purged_intervals} / {fold.test_intervals} / {fold.censored_intervals}</td>
              <td>{fold.eligible_trials} / {fold.ineligible_trials}</td>
              <td>{fold.selected_trial_content_hash ? <code>{fold.selected_trial_content_hash.slice(0, 16)}</code> : "none"}</td>
              <td>{fold.selection_tie === null ? "n/a" : fold.selection_tie ? "yes" : "no"}</td>
            </tr>
          ))}
        </tbody>
      </DataTable>
    </section>
  );
}

/** Read-only campaign tabulation: counts and identities only. No verdict, order of merit or p-value. */
export function CampaignSummaryView({ page }: { page: CampaignSummaryPage }) {
  return (
    <>
      <section className="panel" aria-label="Campaign identity">
        <ul className="chip-list" aria-label="Evidence labels">
          {page.labels.map((label) => <li key={label} className="badge badge-warning" data-campaign-label={label}><strong>{label}</strong></li>)}
        </ul>
        <dl className="key-value-grid">
          <div><dt>As of (UTC)</dt><dd><time dateTime={page.as_of}>{utc(page.as_of)}</time></dd></div>
          <div><dt>Content hash</dt><dd><code data-content-hash>{page.content_hash}</code></dd></div>
          <div><dt>Studies</dt><dd>{page.study_count} of limit {page.limit}{page.truncated ? " (truncated; more exist)" : ""}</dd></div>
          <div>
            <dt>Planned-trial denominator (sum)</dt>
            <dd data-denominator>{page.planned_trial_denominator_sum}{page.planned_trial_denominator_complete ? "" : " (incomplete: some studies have no readable report)"}</dd>
          </div>
          <div><dt>Holdout boundary (exclusive, UTC)</dt><dd><time dateTime={page.holdout_boundary_exclusive}>{utc(page.holdout_boundary_exclusive)}</time> — never read</dd></div>
          <div><dt>Claim</dt><dd>{page.claim_statement}</dd></div>
        </dl>
        {page.reason_codes.length > 0 && (
          <ul aria-label="Campaign notes">
            {page.reason_codes.map((entry) => (
              <li key={`${entry.study_id}:${entry.code}`}>{entry.study_id ? <code>{entry.study_id}</code> : "Campaign"}: {reasonText(entry.code)}</li>
            ))}
          </ul>
        )}
      </section>
      {page.studies.length === 0 ? (
        <section className="panel" aria-label="Campaign studies" data-campaign-state="UNAVAILABLE">
          <p className="empty-state">UNAVAILABLE: no study is tabulated. No evidence is inferred in its place.</p>
        </section>
      ) : (
        <div aria-label="Campaign studies" data-campaign-state={page.state}>
          {page.studies.map((study) => <StudyDetail key={study.study_id} study={study} />)}
        </div>
      )}
    </>
  );
}

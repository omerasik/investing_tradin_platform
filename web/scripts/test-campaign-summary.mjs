import assert from "node:assert/strict";

import { hasForbiddenCampaignKey, parseCampaignSummary } from "../app/lib/campaign-summary.ts";

const H1 = "a".repeat(64);
const H2 = "b".repeat(64);
const fold = (k, over = {}) => ({
  fold: k, status: "SELECTED_ON_TRAIN", train_intervals: 100, purged_intervals: 3, test_intervals: 50, censored_intervals: 1,
  eligible_trials: 4, ineligible_trials: 0, flags: [], selected_trial_content_hash: H1,
  train_selection_metric_value: "0.123456789012345678", selection_tie: false, ...over,
});
const excluded = (k) => fold(k, {
  status: "EXCLUDED_NO_ELIGIBLE_TRIAL_ON_TRAIN", eligible_trials: 0, ineligible_trials: 4,
  selected_trial_content_hash: null, train_selection_metric_value: null, selection_tie: null,
});
const study = (id = "00000000-0000-0000-0000-000000000001", over = {}) => ({
  study_id: id, walk_forward_report_hash: H1, planned_trial_count: 8, authority_rerun_hash: H2, status: "AVAILABLE", reason_codes: [],
  fold_count: 2, folds: [fold(0), excluded(1)],
  selection_stability: { distinct_selected_trials: 1, selection_count_by_trial_content_hash: { [H1]: 1 } },
  interval_totals: { purged_intervals: 6, censored_intervals: 2, excluded_folds: 1, selected_folds: 1, tied_selection_folds: 0 },
  ...over,
});
const page = (over = {}) => ({
  state: "AVAILABLE", as_of: "2026-12-01T00:00:00Z", limit: 20, truncated: false, reason_codes: [],
  labels: ["GROSS_NON_PROMOTABLE", "SEARCH_NON_AUTHORITATIVE", "RESEARCH_ONLY"], claim_statement: "no profitability claim",
  holdout_boundary_exclusive: "2026-08-20T00:00:00.000000+00:00", study_count: 1, planned_trial_denominator_sum: 8,
  planned_trial_denominator_complete: true, studies: [study()], schema_version: "research-campaign-summary-v1", content_hash: "c".repeat(64), ...over,
});

const ok = parseCampaignSummary(page());
assert.ok(ok);
assert.deepEqual(ok.labels, ["GROSS_NON_PROMOTABLE", "SEARCH_NON_AUTHORITATIVE", "RESEARCH_ONLY"]);
assert.equal(ok.studies[0].selection_counts[0].count, 1);

// Unavailable page and unavailable study keep their stable reason codes.
const unavailableStudy = { study_id: "s1", status: "UNAVAILABLE", reason_codes: ["AUTHORITY_RERUN_MISSING"], walk_forward_report_hash: H1, planned_trial_count: 3 };
const unavailable = parseCampaignSummary(page({
  state: "UNAVAILABLE", reason_codes: [{ study_id: "s1", code: "AUTHORITY_RERUN_MISSING" }], studies: [unavailableStudy],
  planned_trial_denominator_sum: 3,
}));
assert.ok(unavailable);
assert.equal(unavailable.studies[0].folds.length, 0);
assert.ok(parseCampaignSummary(page({
  state: "UNAVAILABLE", reason_codes: [{ study_id: "", code: "NO_STUDIES_SUPPLIED" }], studies: [], study_count: 0,
  planned_trial_denominator_sum: 0, planned_trial_denominator_complete: false,
})));
assert.ok(parseCampaignSummary(page({
  state: "UNAVAILABLE", reason_codes: [{ study_id: "", code: "SOURCE_READ_FAILED" }], studies: [], study_count: 0,
  planned_trial_denominator_sum: 0, planned_trial_denominator_complete: false,
})));

// Forbidden verdict-like keys are refused at any depth.
for (const key of ["rank", "score", "expected_return", "size", "order", "buy", "sell", "ready", "verdict", "p_value", "fdr", "sharpe_deflated", "Verdict"]) {
  assert.equal(parseCampaignSummary({ ...page(), [key]: 1 }), null, `page key ${key}`);
  assert.equal(parseCampaignSummary(page({ studies: [{ ...study(), [key]: 1 }] })), null, `study key ${key}`);
  assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { folds: [{ ...fold(0), [key]: 1 }, excluded(1)] })] })), null, `fold key ${key}`);
}
assert.equal(hasForbiddenCampaignKey({ a: [{ p_value: 1 }] }), true);
// The embedded parameter-robustness description is not part of this page's contract.
assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { parameter_robustness: {} })] })), null);

// Labels are mandatory and exact.
assert.equal(parseCampaignSummary(page({ labels: ["SEARCH_NON_AUTHORITATIVE", "RESEARCH_ONLY"] })), null);
assert.equal(parseCampaignSummary(page({ labels: ["PROMOTABLE", "SEARCH_NON_AUTHORITATIVE", "RESEARCH_ONLY"] })), null);
assert.equal(parseCampaignSummary(page({ claim_statement: "profitable" })), null);

// Contradictions and shape errors fail closed.
assert.equal(parseCampaignSummary(null), null);
assert.equal(parseCampaignSummary({ ...page(), extra: 1 }), null);
assert.equal(parseCampaignSummary(page({ state: "READY" })), null);
assert.equal(parseCampaignSummary(page({ schema_version: "v2" })), null);
assert.equal(parseCampaignSummary(page({ content_hash: "nope" })), null);
assert.equal(parseCampaignSummary(page({ study_count: 2 })), null);
assert.equal(parseCampaignSummary(page({ state: "UNAVAILABLE" })), null, "UNAVAILABLE needs a stable reason");
assert.equal(parseCampaignSummary(page({ studies: [unavailableStudy] })), null, "AVAILABLE page with an unavailable study");
assert.equal(parseCampaignSummary(page({ reason_codes: [{ study_id: "s1", code: "X" }] })), null);
assert.equal(parseCampaignSummary(page({ studies: [] , study_count: 0 })), null);
assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { fold_count: 3 })] })), null);
assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { reason_codes: ["X"] })] })), null);
assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { interval_totals: { purged_intervals: 0, censored_intervals: 0, excluded_folds: 0, selected_folds: 0, tied_selection_folds: 0 } })] })), null);
assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { folds: [fold(0, { selected_trial_content_hash: null }), excluded(1)] })] })), null);
assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { folds: [fold(0, { train_selection_metric_value: "NaN" }), excluded(1)] })] })), null);
assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { folds: [fold(0), { ...excluded(1), selection_tie: false }] })] })), null);
assert.equal(parseCampaignSummary(page({ studies: [study(undefined, { selection_stability: { distinct_selected_trials: 2, selection_count_by_trial_content_hash: { [H1]: 1 } } })] })), null);
const noTables = { ...study() };
delete noTables.folds;
assert.equal(parseCampaignSummary(page({ studies: [noTables] })), null);
const noReport = { ...study() };
delete noReport.walk_forward_report_hash;
assert.equal(parseCampaignSummary(page({ studies: [noReport] })), null);

console.log("PASS: campaign summary parser is strict, fail-closed, labelled GROSS_NON_PROMOTABLE and verdict-free.");

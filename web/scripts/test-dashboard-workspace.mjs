import assert from "node:assert/strict";

import { resolveDashboardWorkspaceReferences } from "../app/dashboard-workspace.ts";
import { crossViewMismatch, evidenceMismatch } from "../app/(protected)/strategy-lab/evidence-consistency.ts";

const discovered = {
  state: "AVAILABLE",
  feature_definition_id: "00000000-0000-0000-0000-000000000001",
  feature_instrument: "DEMO:XNAS:DEMO_EQ_A",
  feature_dataset_version: "module1b-demo-evidence-v1",
  feature_decision_time: "2025-02-03T04:00:00Z",
  scorecard_id: "00000000-0000-0000-0000-000000000002",
  regime_run_id: "00000000-0000-0000-0000-000000000003",
  portfolio_construction_run_id: "00000000-0000-0000-0000-000000000004",
  sre_service_version_id: "00000000-0000-0000-0000-000000000005",
  news_instrument: "DEMO:XNAS:DEMO_EQ_A",
  instrument_id: "DEMO:XNAS:DEMO_EQ_A",
  strategy_id: "00000000-0000-0000-0000-000000000006",
  experiment_id: "00000000-0000-0000-0000-000000000007",
  investment_thesis_id: "00000000-0000-0000-0000-000000000008",
  investment_portfolio_id: "demo-investment",
  paper_intent_id: "00000000-0000-0000-0000-000000000009",
  paper_account_id: "demo-paper",
};

const auto = resolveDashboardWorkspaceReferences({ dashboardOrigin: "http://127.0.0.1:3000" }, discovered);
assert.equal(auto.scorecardId, discovered.scorecard_id);
assert.equal(auto.strategyId, discovered.strategy_id);
assert.equal(auto.paperAccountId, "demo-paper");

const configured = resolveDashboardWorkspaceReferences({
  dashboardOrigin: "http://127.0.0.1:3000",
  scorecardId: "11111111-1111-1111-1111-111111111111",
  strategyId: "22222222-2222-2222-2222-222222222222",
  investmentPortfolioId: "reviewed-portfolio",
}, discovered);
assert.equal(configured.scorecardId, "11111111-1111-1111-1111-111111111111");
assert.equal(configured.strategyId, "22222222-2222-2222-2222-222222222222");
assert.equal(configured.investmentPortfolioId, "reviewed-portfolio");

const empty = resolveDashboardWorkspaceReferences({ dashboardOrigin: "http://127.0.0.1:3000" });
assert.equal(empty.scorecardId, undefined);
assert.equal(empty.paperOrderIntentId, undefined);

console.log("PASS: dashboard discovery resolver preserves explicit configuration and empty availability.");

// Stage B.1.2b: a visualization is withheld unless its evidence is the study shown and both views share one result set.
const studyId = "33333333-3333-3333-3333-333333333333";
const evidence = {
  study_id: studyId, study_content_hash: "c".repeat(64), manifest_hash: "m".repeat(64),
  results_digest: "d".repeat(64), result_count: 4, trial_count: 6,
};
const shown = { studyId, contentHash: evidence.study_content_hash, latestManifestHash: evidence.manifest_hash, resultCount: 4 };
assert.equal(evidenceMismatch(evidence, shown), null);
assert.equal(evidenceMismatch(evidence, { studyId }), null, "detail unavailable: only the study id is bound");
assert.match(evidenceMismatch({ ...evidence, study_id: "44444444-4444-4444-4444-444444444444" }, shown), /different study/);
assert.match(evidenceMismatch({ ...evidence, study_content_hash: "x".repeat(64) }, shown), /content hash/);
assert.match(evidenceMismatch({ ...evidence, manifest_hash: "n".repeat(64) }, shown), /manifest/);
assert.match(evidenceMismatch({ ...evidence, manifest_hash: null }, shown), /manifest/);
assert.equal(evidenceMismatch({ ...evidence, manifest_hash: null }, { ...shown, latestManifestHash: null }), null);
assert.match(evidenceMismatch({ ...evidence, result_count: 5 }, shown), /result count/);

assert.equal(crossViewMismatch(evidence, { ...evidence }), null);
assert.equal(crossViewMismatch(undefined, evidence), null, "no heatmap read: nothing to compare");
assert.equal(crossViewMismatch(evidence, undefined), null);
assert.match(crossViewMismatch(evidence, { ...evidence, results_digest: "e".repeat(64) }), /digests differ/);
assert.match(crossViewMismatch(evidence, { ...evidence, manifest_hash: "n".repeat(64) }), /digests differ/);
assert.match(crossViewMismatch(evidence, { ...evidence, study_content_hash: "x".repeat(64) }), /different studies/);

console.log("PASS: Strategy Lab visual analytics fail closed on any evidence mismatch.");

import { evidenceClass } from "../app/lib/evidence-class.ts";

assert.equal(evidenceClass("REAL_DATA_RESEARCH_EVIDENCE"), "REAL");
assert.equal(evidenceClass("SYNTHETIC_ENGINEERING_EVIDENCE_ONLY"), "SYNTHETIC");
assert.equal(evidenceClass("UNAVAILABLE"), "UNVERIFIED");
assert.equal(evidenceClass("REAL_DATA_UNAVAILABLE"), "UNVERIFIED");
assert.equal(evidenceClass("NOT_REAL_DATA_RESEARCH_EVIDENCE"), "UNVERIFIED");
assert.equal(evidenceClass(undefined), "UNVERIFIED");
assert.equal(evidenceClass("RECOVERED_FROM_ARCHIVE"), "RECOVERED");
assert.equal(evidenceClass("UNAVAILABLE", true), "SYNTHETIC");
assert.equal(evidenceClass("REAL_DATA_RESEARCH_EVIDENCE", true), "CONFLICT");

console.log("PASS: evidence class presentation fails closed (synthetic wins, conflicts flagged, unknown is unverified).");

import { EVIDENCE_CLASS_LABEL } from "../app/lib/evidence-class.ts";

// Inline (text-only) dashboard rendering uses EVIDENCE_CLASS_LABEL[evidenceClass(raw)]; raw backend text is never shown as-is.
assert.equal(EVIDENCE_CLASS_LABEL[evidenceClass("SYNTHETIC_ENGINEERING_EVIDENCE_ONLY")], "SYNTHETIC - NOT MARKET DATA");
assert.equal(EVIDENCE_CLASS_LABEL[evidenceClass("SOMETHING_NEW")], "PROVENANCE UNVERIFIED");
assert.equal(EVIDENCE_CLASS_LABEL[evidenceClass("REAL_DATA_RESEARCH_EVIDENCE", true)], "CONFLICT - TREAT AS UNVERIFIED");

console.log("PASS: inline evidence-class labels fail closed.");

import {
  ROBUSTNESS_BANNER, robustnessCounts, robustnessMarkersIntact, robustnessPath, sameSignText, statText,
} from "../app/lib/strategy-lab-robustness.ts";

const robustPoint = (over) => ({
  space_index: 0, parameters: { a: "1" }, metric: "0.100000000000000000", neighbour_count: 2, missing_neighbour_count: 0,
  complete: true, same_sign_neighbour_count: 2, neighbour_min: "0.05", neighbour_median: "0.07", neighbour_max: "0.09",
  worst_neighbour_minus_point: "-0.05", ...over,
});
const robustView = {
  numeric_tier: "SEARCH_NON_AUTHORITATIVE", economics: "GROSS_NON_PROMOTABLE", verdict: "NONE_NO_THRESHOLD_APPROVED",
  net_profitability: "UNAVAILABLE", holdout_data: "NOT_READ",
};
assert.deepEqual([...ROBUSTNESS_BANNER], ["GROSS", "NON-PROMOTABLE", "NO VERDICT", "HOLDOUT NOT READ"]);
assert.equal(robustnessPath("s/1", "total return"), "/operator-dashboard/strategy-lab/studies/s%2F1/robustness?metric=total%20return");
assert.equal(robustnessMarkersIntact(robustView), true);
for (const key of Object.keys(robustView)) assert.equal(robustnessMarkersIntact({ ...robustView, [key]: "X" }), false, `${key} marker required`);
assert.deepEqual(robustnessCounts([]), { points: 0, incomplete: 0, missingNeighbours: 0 });
assert.deepEqual(
  robustnessCounts([robustPoint({}), robustPoint({ complete: false, missing_neighbour_count: 2 }), robustPoint({ complete: false, missing_neighbour_count: 1 })]),
  { points: 3, incomplete: 2, missingNeighbours: 3 },
);
assert.equal(statText(null), "UNAVAILABLE");
assert.equal(statText("0.05"), "0.05", "stored text is shown verbatim");
assert.equal(sameSignText(robustPoint({ same_sign_neighbour_count: 1 })), "1 of 2");

console.log("PASS: Strategy Lab parameter stability keeps gross / no-verdict / holdout-not-read markers and never invents numbers.");

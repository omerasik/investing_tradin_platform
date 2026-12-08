import assert from "node:assert/strict";

import { combinedEvidenceClass } from "../app/lib/evidence-class.ts";
import { hasForbiddenOpportunityKey, parseOpportunityReview } from "../app/lib/opportunity-review.ts";

const item = (over = {}) => ({
  instrument: "BTCUSDT",
  study_id: "00000000-0000-0000-0000-000000000001",
  trial_id: "00000000-0000-0000-0000-000000000002",
  as_of: "2026-12-01T00:00:00Z",
  evidence_class: "REAL_DATA_RESEARCH_EVIDENCE",
  authority: "NOT_VALIDATED",
  signal_claim: "NOT_VALIDATED",
  signal_decided_at: "2026-11-30T00:00:00Z",
  watchlist_status: "NOT_IN_ACTIVE_WATCHLIST",
  lifecycle_stage: null,
  missing_evidence: ["MISSING_WATCHLIST_APPROVAL", "MISSING_ACCOUNT", "MISSING_NET_COST_ASSUMPTIONS", "HOLDOUT_UNOPENED", "MISSING_VALUATION"],
  owner_gates: ["OR-11", "OR-6", "OR-7", "OR-9"],
  reasons: ["CANDIDATE_LIFECYCLE_NOT_LOADED"],
  ...over,
});
const page = (over = {}) => ({
  state: "AVAILABLE", as_of: "2026-12-01T00:00:00Z", limit: 50, returned: 1, truncated: false,
  ordering: "INSTRUMENT_STUDY_TRIAL_ASCENDING_NOT_A_PREFERENCE", items: [item()], reasons: [],
  claim: "REVIEW_QUEUE_NOT_A_RANKING_OR_RECOMMENDATION", schema_version: "opportunity-review-v1",
  content_hash: "a".repeat(64), ...over,
});

const ok = parseOpportunityReview(page());
assert.ok(ok);
assert.equal(ok.items[0].authority, "NOT_VALIDATED");
assert.deepEqual(ok.items[0].owner_gates, ["OR-11", "OR-6", "OR-7", "OR-9"]);

const empty = parseOpportunityReview(page({ state: "UNAVAILABLE", returned: 0, items: [], reasons: ["NO_CANDIDATE_OR_SIGNAL_IN_THE_STORED_EVIDENCE"] }));
assert.ok(empty);
assert.equal(empty.items.length, 0);

// Forbidden keys are rejected at any depth and in any case.
for (const key of ["rank", "score", "expected_return", "size", "order", "buy", "sell", "ready", "Rank", "READY"]) {
  assert.equal(parseOpportunityReview({ ...page(), [key]: 1 }), null, `page key ${key}`);
  assert.equal(parseOpportunityReview(page({ items: [{ ...item(), [key]: 1 }] })), null, `item key ${key}`);
}
assert.equal(hasForbiddenOpportunityKey({ a: [{ b: { score: 1 } }] }), true);
assert.equal(hasForbiddenOpportunityKey({ a: [{ b: { instrument: "x" } }] }), false);

// Shape mismatches fail closed.
assert.equal(parseOpportunityReview(null), null);
assert.equal(parseOpportunityReview([]), null);
assert.equal(parseOpportunityReview({ ...page(), extra: true }), null);
const noHash = page();
delete noHash.content_hash;
assert.equal(parseOpportunityReview(noHash), null);
assert.equal(parseOpportunityReview(page({ content_hash: "xyz" })), null);
assert.equal(parseOpportunityReview(page({ state: "READY" })), null);
assert.equal(parseOpportunityReview(page({ claim: "RECOMMENDATION" })), null);
assert.equal(parseOpportunityReview(page({ schema_version: "opportunity-review-v2" })), null);
assert.equal(parseOpportunityReview(page({ ordering: "BEST_FIRST" })), null);
assert.equal(parseOpportunityReview(page({ as_of: "not-a-date" })), null);
assert.equal(parseOpportunityReview(page({ returned: 2 })), null);
assert.equal(parseOpportunityReview(page({ items: [], returned: 0 })), null);
assert.equal(parseOpportunityReview(page({ state: "UNAVAILABLE" })), null);
assert.equal(parseOpportunityReview(page({ items: [item({ authority: "VALIDATED" })] })), null);
assert.equal(parseOpportunityReview(page({ items: [item({ missing_evidence: ["MISSING_SOMETHING_NEW"] })] })), null);
assert.equal(parseOpportunityReview(page({ items: [item({ owner_gates: ["gate-9"] })] })), null);
assert.equal(parseOpportunityReview(page({ items: [item({ study_id: "nope" })] })), null);
assert.equal(parseOpportunityReview(page({ items: [item({ watchlist_status: "BUY" })] })), null);

// Synthetic always wins at page level; mixed or unknown provenance stays unverified.
const synthetic = item({ evidence_class: "SYNTHETIC_ENGINEERING_EVIDENCE_ONLY", trial_id: "00000000-0000-0000-0000-000000000003" });
assert.equal(combinedEvidenceClass([item().evidence_class, synthetic.evidence_class]), "SYNTHETIC");
assert.equal(combinedEvidenceClass([item().evidence_class]), "REAL");
assert.equal(combinedEvidenceClass([item().evidence_class, "UNAVAILABLE"]), "UNVERIFIED");
assert.equal(combinedEvidenceClass([]), null);

console.log("PASS: opportunity review parser is strict, fail-closed and rejects rank/score/return/size/order/side/ready keys.");

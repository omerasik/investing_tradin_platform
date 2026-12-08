import assert from "node:assert/strict";

import { PIT_FAMILIES, hasForbiddenPitKey, parsePitEvidenceCoverage } from "../app/lib/pit-evidence-coverage.ts";

const family = (name, over = {}) => ({
  family: name, scope: name === "MACRO_PIT" ? "GLOBAL" : "INSTRUMENT", status: "PRESENT", staleness_assessment: "UNASSESSED",
  latest_knowledge_time: "2026-11-30T00:00:00+00:00", latest_effective_time: "2026-11-29T00:00:00+00:00",
  row_count: 12, row_count_capped: false, evidence_class: "REAL_DATA_RESEARCH_EVIDENCE",
  reasons: ["STALE_THRESHOLD_NOT_SUPPLIED"], ...over,
});
const missing = (name) => family(name, {
  status: "MISSING", latest_knowledge_time: null, latest_effective_time: null, row_count: 0, reasons: [],
});
const instrument = (id = "BTCUSDT", over = {}) => ({
  instrument_id: id,
  families: PIT_FAMILIES.map((name) => (name === "PRICE_CANDLES_DEVELOPMENT" ? family(name) : missing(name))),
  ...over,
});
const page = (over = {}) => ({
  state: "AVAILABLE", as_of: "2026-12-01T00:00:00+00:00", limit: 50, returned: 1, truncated: false, row_cap: 1000,
  stale_after_seconds: {}, ordering: "INSTRUMENT_ID_ASCENDING_NOT_A_PREFERENCE", instruments: [instrument()], reasons: [],
  claim: "COVERAGE_DESCRIPTION_NOT_READINESS", schema_version: "pit-evidence-coverage-v1", content_hash: "c".repeat(64), ...over,
});

const ok = parsePitEvidenceCoverage(page());
assert.ok(ok);
assert.equal(ok.instruments[0].families[3].staleness_assessment, "UNASSESSED");
assert.equal(ok.instruments[0].families[0].status, "MISSING");

const empty = parsePitEvidenceCoverage(page({ state: "UNAVAILABLE", returned: 0, instruments: [], reasons: ["NO_INSTRUMENT_IN_THE_STORED_EVIDENCE"] }));
assert.ok(empty);

// Assessed thresholds permit ASSESSED_* only for the families that carry one.
const assessed = page({
  stale_after_seconds: { PRICE_CANDLES_DEVELOPMENT: 86400 },
  instruments: [instrument("BTCUSDT", { families: PIT_FAMILIES.map((name) => (name === "PRICE_CANDLES_DEVELOPMENT"
    ? family(name, { status: "STALE", staleness_assessment: "ASSESSED_STALE", reasons: [] }) : missing(name))) })],
});
assert.ok(parsePitEvidenceCoverage(assessed));
assert.equal(parsePitEvidenceCoverage(page({ instruments: [instrument("BTCUSDT", { families: assessed.instruments[0].families })] })), null,
  "an assessment without a supplied threshold is invented");

for (const key of ["rank", "score", "expected_return", "size", "order", "buy", "sell", "ready", "Ready"]) {
  assert.equal(parsePitEvidenceCoverage({ ...page(), [key]: 1 }), null, `page key ${key}`);
  const bad = instrument();
  bad.families[3] = { ...bad.families[3], [key]: 1 };
  assert.equal(parsePitEvidenceCoverage(page({ instruments: [bad] })), null, `family key ${key}`);
}
assert.equal(hasForbiddenPitKey({ a: [{ score: 1 }] }), true);

assert.equal(parsePitEvidenceCoverage(null), null);
assert.equal(parsePitEvidenceCoverage({ ...page(), extra: 1 }), null);
assert.equal(parsePitEvidenceCoverage(page({ claim: "READY" })), null);
assert.equal(parsePitEvidenceCoverage(page({ schema_version: "v2" })), null);
assert.equal(parsePitEvidenceCoverage(page({ ordering: "BEST_FIRST" })), null);
assert.equal(parsePitEvidenceCoverage(page({ content_hash: "zz" })), null);
assert.equal(parsePitEvidenceCoverage(page({ returned: 2 })), null);
assert.equal(parsePitEvidenceCoverage(page({ state: "UNAVAILABLE" })), null);
assert.equal(parsePitEvidenceCoverage(page({ stale_after_seconds: { OTHER: 1 } })), null);
assert.equal(parsePitEvidenceCoverage(page({ stale_after_seconds: { NEWS: 0 } })), null);

const brokenFamily = (over) => {
  const inst = instrument();
  inst.families[3] = { ...inst.families[3], ...over };
  return parsePitEvidenceCoverage(page({ instruments: [inst] }));
};
assert.equal(brokenFamily({ status: "READY" }), null);
assert.equal(brokenFamily({ status: "MISSING" }), null, "MISSING must carry no times or rows");
assert.equal(brokenFamily({ latest_knowledge_time: null }), null, "PRESENT needs a knowledge time");
assert.equal(brokenFamily({ row_count: 0 }), null);
assert.equal(brokenFamily({ staleness_assessment: "ASSESSED_STALE" }), null);
assert.equal(brokenFamily({ latest_knowledge_time: "yesterday" }), null);
assert.equal(brokenFamily({ reasons: ["lower case"] }), null);
assert.equal(brokenFamily({ scope: "GLOBAL" }), null);
const shortFamilies = instrument();
shortFamilies.families.pop();
assert.equal(parsePitEvidenceCoverage(page({ instruments: [shortFamilies] })), null);
const swapped = instrument();
swapped.families.reverse();
assert.equal(parsePitEvidenceCoverage(page({ instruments: [swapped] })), null);
assert.equal(parsePitEvidenceCoverage(page({ instruments: [instrument("../etc")] })), null);

console.log("PASS: PIT evidence coverage parser is strict, fail-closed and shows UNASSESSED as-is.");

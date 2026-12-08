import assert from "node:assert/strict";

import { WATCHLIST_UNRESOLVED_CODES, parseWatchlistGate } from "../app/lib/watchlist-gate.ts";

const gate = (over = {}) => ({ gate: "OR-9", topic: "which candidates to watch, alerts", status: "OPEN", evidence: "no ACTIVE watch list recorded", ...over });
const overview = (gates) => ({ owner_gates: gates });

assert.deepEqual(parseWatchlistGate(overview([gate({ gate: "OR-7" }), gate()])), {
  status: "OPEN", topic: "which candidates to watch, alerts", evidence: "no ACTIVE watch list recorded",
});
assert.equal(parseWatchlistGate(overview([gate({ status: "SATISFIED" })])).status, "SATISFIED");

// Absent, duplicated or malformed gates are UNAVAILABLE, never assumed satisfied.
assert.equal(parseWatchlistGate(null), null);
assert.equal(parseWatchlistGate({}), null);
assert.equal(parseWatchlistGate(overview([])), null);
assert.equal(parseWatchlistGate(overview([gate({ gate: "OR-7" })])), null);
assert.equal(parseWatchlistGate(overview([gate(), gate()])), null);
assert.equal(parseWatchlistGate(overview([gate({ status: "READY" })])), null);
assert.equal(parseWatchlistGate(overview([gate({ topic: "" })])), null);
assert.equal(parseWatchlistGate(overview([gate({ evidence: 3 })])), null);

assert.deepEqual(WATCHLIST_UNRESOLVED_CODES.map((entry) => entry.code), [
  "MISSING_OWNER_WATCH_SELECTION_OR_9", "MISSING_OWNER_APPROVAL_OR_9",
]);

console.log("PASS: OR-9 gate extraction is fail-closed.");

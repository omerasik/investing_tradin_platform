// The paper emergency stop: on, off, or not known. Nothing unexpected may read as "off".
import assert from "node:assert/strict";
import { emergencyStop, stopWords } from "../app/lib/emergency-stop.ts";

const command = (entry) => ({ state: "AVAILABLE", value: { states: entry ? [{ id: "kill-switch", freshness: "QUERY_AT_REQUEST", ...entry }] : [] } });
const stop = { scope: "GLOBAL", switched_on_at: "2026-12-01T00:00:00Z", actor: "operator" };

assert.deepEqual(emergencyStop(command({ status: "AVAILABLE", details: { active: [] } })), { state: "off" });
assert.deepEqual(emergencyStop(command({ status: "BLOCKED", details: { active: [stop] } })),
  { state: "on", stops: [{ scope: "GLOBAL", switchedOnAt: "2026-12-01T00:00:00Z", actor: "operator" }] });
for (const [name, result] of [
  ["overview not read", { state: "ERROR", detail: "x" }],
  ["part missing", command(null)],
  ["no log", command({ status: "UNAVAILABLE", freshness: "NO_CONFIGURED_SOURCE", details: {} })],
  ["log not readable", command({ status: "ERROR", details: {} })],
  ["status and list disagree: list", command({ status: "AVAILABLE", details: { active: [stop] } })],
  ["status and list disagree: status", command({ status: "BLOCKED", details: { active: [] } })],
  ["incomplete stop", command({ status: "BLOCKED", details: { active: [{ scope: "GLOBAL" }] } })],
  ["empty item", command({ status: "BLOCKED", details: { active: [null] } })],
]) assert.equal(emergencyStop(result).state, "unknown", name);

assert.equal(stopWords("GLOBAL"), "Every paper order");
assert.equal(stopWords("INSTRUMENT:US:XNYS:ABC"), "Paper orders in US:XNYS:ABC");
assert.match(stopWords("EXCHANGE:XNYS"), /^Every paper order/, "an order names no exchange, so the stop covers all");
assert.match(stopWords("ASSET_CLASS:EQUITY"), /^Every paper order/);
assert.equal(stopWords("SOMETHING"), "SOMETHING");
console.log("emergency stop: ok");

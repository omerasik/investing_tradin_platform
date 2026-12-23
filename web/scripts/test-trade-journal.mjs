import assert from "node:assert/strict";
import { buildTrade, compareDecimals, EMPTY_JOURNAL_FORM, formOf, hindsightNotes, journalLinkOf, journalRefusal, multiplyDecimals, plannedTradeOf, validateHistory, validateJournal } from "../app/lib/trade-journal.ts";

const row = (change = {}) => ({ trade_id: "t", revision: 1, status: "CLOSED", instrument_name: "ABC", currency: "USD", direction: "LONG", quantity: "10.00000000", entry_date: "2026-01-05",
  entry_price: "100.00000000", stop_price: "95.00000000", setup: null, reason: "r", exit_date: "2026-01-09", exit_price: "112.50000000", fees: "3.00000000", followed_plan: null, lesson: null,
  void_reason: null, recorded_at: "2026-01-09T00:00:00Z", planned_risk: "50.00000000", net_result: "122.00000000", r_multiple: "2.44000000", ...change });
const listed = (change = {}) => ({ ...row(), changed_plan_fields: [], entered_after_the_end: false, ...change });
const open = { status: "OPEN", exit_date: null, exit_price: null, fees: null, net_result: null, r_multiple: null };
const group = (change = {}) => ({ name: null, trades: 1, winners: 1, losers: 0, net_result: "122.00000000", average_result: "122.00000000", win_rate: "1.00000000", average_r: "2.44000000", trades_with_stop: 1, ...change });
const block = (change = {}) => ({ ...group(), currency: "USD", win_rate_low: "0.20654931", win_rate_high: "1.00000000", average_win: "122.00000000", average_loss: null, profit_factor: null, largest_loss: null,
  drawdown: "0.00000000", fees: "3.00000000", first_exit: "2026-01-09", last_exit: "2026-01-09", plan_changed: 0, entered_after_the_end: 0, by_setup: [group()], by_plan: [group()], ...change });
const body = (change = {}) => ({ version: "personal-trade-journal-v1", evidence_classification: "USER_PROVIDED_UNVERIFIED", total: 2, open: 1, offset: 0, limit: 50,
  trades: [listed(open), listed()], statistics: [block()], ...change });
const reason = (value) => { const result = validateJournal(value); return result.ok ? "ok" : result.reason; };

assert.equal(reason(body()), "ok");
assert.equal(reason(body({ version: "v2" })), "JOURNAL_VERSION_UNSUPPORTED");
assert.equal(reason(body({ total: 3 })), "STATISTICS_DO_NOT_COVER_THE_JOURNAL");
assert.equal(reason(body({ statistics: [block({ by_setup: [group(), group()] })] })), "STATISTICS_DO_NOT_ADD_UP");
assert.equal(reason(body({ statistics: [block({ profit_factor: 3 })] })), "STATISTICS_INVALID");
assert.equal(reason(body({ trades: [listed({ ...open, net_result: "1" })] })), "TRADE_RESULT_WITHOUT_EXIT", "an open trade has no result");
assert.equal(reason(body({ trades: [listed({ stop_price: null })] })), "TRADE_R_WITHOUT_STOP", "R needs a stop");
assert.equal(reason(body({ trades: [listed({ status: "VOIDED" })] })), "TRADE_STATE_INVALID", "a removed trade is never listed");
assert.equal(reason(body({ trades: [listed({ quantity: 10 })] })), "TRADE_NUMBER_INVALID");
assert.equal(validateHistory({ version: "personal-trade-journal-v1", revisions: [row(), row({ revision: 2 })] }).ok, true);
assert.equal(validateHistory({ version: "personal-trade-journal-v1", revisions: [row(), row({ revision: 3 })] }).reason, "HISTORY_HAS_A_GAP");

const TODAY = "2026-01-10";
const empty = buildTrade(EMPTY_JOURNAL_FORM, TODAY);
assert.deepEqual(Object.keys(empty.problems).sort(), ["currency", "direction", "entry_date", "entry_price", "instrument_name", "quantity", "reason"], "a stop and a setup are optional");
const form = formOf(row());
assert.deepEqual([form.quantity, form.exit_price, form.stop_price, form.followed_plan], ["10", "112.5", "95", ""], "whole numbers keep their zeros");
assert.deepEqual(buildTrade(form, TODAY).payload, { instrument_name: "ABC", currency: "USD", direction: "LONG", quantity: "10", entry_date: "2026-01-05", entry_price: "100", stop_price: "95", setup: null,
  reason: "r", exit_date: "2026-01-09", exit_price: "112.5", fees: "3", followed_plan: null, lesson: null });
assert.equal("exit_date" in buildTrade({ ...form, state: "OPEN" }, TODAY).payload, false, "an open trade sends no exit");
const problem = (change, field) => buildTrade({ ...form, ...change }, TODAY).problems?.[field];
assert.match(problem({ stop_price: "100" }, "stop_price"), /below/);
assert.match(problem({ direction: "SHORT" }, "stop_price"), /above/);
assert.match(problem({ fees: "" }, "fees"), /Type 0/, "missing fees are asked for, never taken as zero");
assert.match(problem({ exit_date: "2026-01-04" }, "exit_date"), /before/);
assert.match(problem({ entry_date: "2026-01-11", exit_date: "2026-01-12" }, "entry_date"), /future/);
for (const text of ["1,5", "1e3", "-1", "0", "0.123456789"]) assert.ok(problem({ quantity: text }, "quantity"), text);
assert.equal(problem({ exit_price: "0" }, "exit_price"), undefined, "something can become worthless");
assert.equal(compareDecimals("9.5", "10"), -1);
assert.equal(compareDecimals("100000000000.00000001", "100000000000"), 1);
assert.equal(multiplyDecimals("18.56100000", "1"), "18.561");
assert.equal(multiplyDecimals("3", "50"), "150", "contracts become the units the price is for");
assert.equal(multiplyDecimals("0.001", "0.00001"), "0.00000001");
assert.equal(multiplyDecimals("0.001", "0.000001"), null, "too small for the journal: left out, not rounded");
assert.equal(multiplyDecimals("999999999999", "10"), null);
for (const text of ["", "1e3", "-1", ".5"]) assert.equal(multiplyDecimals("2", text), null, text);
const link = (plan, planForm) => journalLinkOf({ side: "SHORT", quantity: "2.00000000", ...plan }, { entry_price: " 100.50 ", stop_price: "101", contract_multiplier: "10", ...planForm });
const back = (href) => plannedTradeOf(Object.fromEntries(new URL(href, "http://x").searchParams));
assert.deepEqual(back(link()), { direction: "SHORT", quantity: "20", entry_price: "100.50", stop_price: "101" }, "a plan arrives as it was calculated");
assert.equal(back(link({}, { contract_multiplier: "0.000000001" })).quantity, "");
assert.equal(plannedTradeOf({}), null);
assert.equal(plannedTradeOf({ direction: "UP", quantity: "1" }), null);
assert.deepEqual(plannedTradeOf({ direction: "LONG", quantity: ["1", "2"], entry_price: "<b>", stop_price: "1e9" }), { direction: "LONG", quantity: "", entry_price: "", stop_price: "" });
assert.deepEqual(hindsightNotes(listed({ entered_after_the_end: true, changed_plan_fields: ["stop_price", "reason"] })), ["Entered after it had ended", "Changed later: stop, reason"]);
assert.equal(journalRefusal("some_new_rule"), "some new rule");
assert.match(journalRefusal("trade_changed_since_it_was_read"), /another window/);
console.log("trade journal: ok");

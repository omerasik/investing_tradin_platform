import assert from "node:assert/strict";
import { buildTransactionPayload, reasonLabel, validatePortfolioList, validatePortfolioView, tradeTotal, refusalText } from "../app/lib/personal-portfolio.ts";

const snap = (over = {}) => ({
  base_currency: "USD", cost_basis_convention: "WEIGHTED_AVERAGE_COST_FEES_CAPITALISED", cash: "100.00000000", net_contributions: "100.00000000",
  total_fees: "0.00000000", holdings: [], holdings_cost_basis: "0.00000000", realized_pnl: "0.00000000", valuation_status: "NO_OPEN_POSITIONS",
  unvalued_instruments: [], valued_market_value: "0.00000000", holdings_market_value: "0.00000000", total_value: "100.00000000",
  unrealized_pnl: "0.00000000", total_pnl: "0.00000000", allocation: null, allocation_unavailable_reason: null, concentration: null,
  concentration_unavailable_reason: null, unavailable_metrics: [], verified_market_evidence: "UNAVAILABLE_NO_VERIFIED_MARKET_DATA_SOURCE",
  dividends_received: "0.00000000", interest_received: "0.00000000", account_fees: "0.00000000", prices_before_split: [], ...over,
});
const earned = (over = {}) => ({
  period_return: "0.05000000", annual_return: null, unavailable_reason: null, annual_unavailable_reason: "PERIOD_SHORTER_THAN_ONE_YEAR",
  start: "2026-01-01", end: "2026-03-01", days: 59, calculation_version: "v", ...over,
});
const view = (over = {}, snapOver = {}) => ({
  schema_version: "personal-portfolio-v1", portfolio: { portfolio_id: "p", name: "n", base_currency: "USD", created_at: "x" },
  snapshot: snap(snapOver), transactions: [], manual_valuations: [], recorded_prices: null, evidence_classification: "USER_RECORDED_NOT_BROKER_VERIFIED",
  money_weighted_return: earned(), ...over,
});
const recorded = { provider: "MASSIVE", invented: true, last: "2026-12-04", problems: [] };
const held = (price_source) => ({ quantity: "1", average_cost: "1", cost_basis: "1", market_value: "1", unrealized_pnl: "0", price: "1", price_as_of: "2026-12-04", price_source });
assert.equal(validatePortfolioView(view()).ok, true);
assert.equal(validatePortfolioView(view({ recorded_prices: recorded }, { valuation_status: "COMPLETE_WITH_RECORDED_CLOSES", holdings: [held("RECORDED_CLOSE")] })).ok, true);
for (const [name, body, reason] of [
  ["not object", null, "PORTFOLIO_BODY_NOT_AN_OBJECT"],
  ["schema", view({ schema_version: "x" }), "PORTFOLIO_SCHEMA_VERSION_UNSUPPORTED"],
  ["currency mismatch", view({}, { base_currency: "EUR" }), "PORTFOLIO_CURRENCY_MISMATCH"],
  ["float money", view({}, { cash: 1.5 }), "PORTFOLIO_FIELD_INVALID:cash"],
  ["exponent money", view({}, { cash: "1e3" }), "PORTFOLIO_FIELD_INVALID:cash"],
  ["split without ratio", view({ transactions: [{ transaction_id: "t", transaction_type: "SPLIT", fee: "0", amount: null, quantity: null, price: null, split_new: null, split_old: null }] }), "PORTFOLIO_TRANSACTION_INVALID"],
  ["total without prices", view({}, { valuation_status: "PARTIAL", total_value: "5.00000000" }), "PORTFOLIO_TOTAL_WITHOUT_COMPLETE_VALUATION"],
  ["return without a figure or a reason", view({ money_weighted_return: earned({ period_return: null }) }), "PORTFOLIO_RETURN_INVALID"],
  ["annual rate below one year", view({ money_weighted_return: earned({ annual_return: "0.35000000" }) }), "PORTFOLIO_RETURN_INVALID"],
  ["return missing", view({ money_weighted_return: undefined }), "PORTFOLIO_RETURN_INVALID"],
  ["recorded price without its source", view({}, { holdings: [held("RECORDED_CLOSE")] }), "PORTFOLIO_PRICE_SOURCE_UNSUPPORTED"],
  ["recorded price of another day", view({ recorded_prices: { ...recorded, last: "2026-12-05" } }, { holdings: [held("RECORDED_CLOSE")] }), "PORTFOLIO_PRICE_SOURCE_UNSUPPORTED"],
  ["recorded prices without their problems", view({ recorded_prices: { ...recorded, problems: null } }), "PORTFOLIO_RECORDED_PRICES_INVALID"],
  ["recorded prices left out", view({ recorded_prices: undefined }), "PORTFOLIO_RECORDED_PRICES_INVALID"],
  ["verified-looking price source", view({}, { holdings: [{ quantity: "1", average_cost: "1", cost_basis: "1", market_value: "1", unrealized_pnl: "0", price: "1", price_source: "VERIFIED" }] }), "PORTFOLIO_PRICE_SOURCE_UNSUPPORTED"],
]) {
  const r = validatePortfolioView(body);
  assert.equal(r.ok, false, name);
  assert.equal(r.reason, reason, name);
}
assert.equal(validatePortfolioList({ portfolios: [{ portfolio_id: "a", name: "n", base_currency: "usd" }] }).ok, false);
assert.equal(validatePortfolioList({ portfolios: [] }).ok, true);

const base = { transaction_type: "BUY", trade_date: "2026-12-01", instrument_id: "i", quantity: "10", price: "1.5", fee: "", amount: "", note: "", split_new: "", split_old: "" };
const today = "2026-12-21";
assert.deepEqual(buildTransactionPayload(base, today), { payload: { transaction_type: "BUY", trade_date: "2026-12-01", instrument_id: "i", quantity: "10", price: "1.5", fee: "0" } });
for (const [over, fragment] of [
  [{ trade_date: "2026-12-22" }, "future"], [{ quantity: "0" }, "quantity"], [{ quantity: "1e3" }, "quantity"], [{ price: "-1" }, "price"],
  [{ fee: "-1" }, "Fee"], [{ instrument_id: "" }, "instrument"], [{ transaction_type: "SHORT" }, "type"], [{ quantity: "1.123456789" }, "quantity"],
]) {
  const r = buildTransactionPayload({ ...base, ...over }, today);
  assert.ok("error" in r && r.error.toLowerCase().includes(fragment.toLowerCase()), JSON.stringify(over));
}
assert.deepEqual(buildTransactionPayload({ ...base, transaction_type: "DEPOSIT", amount: "500" }, today), { payload: { transaction_type: "DEPOSIT", trade_date: "2026-12-01", amount: "500" } });
assert.ok("error" in buildTransactionPayload({ ...base, transaction_type: "WITHDRAWAL", amount: "" }, today));
const built = (over) => buildTransactionPayload({ ...base, ...over }, today);
assert.deepEqual(built({ transaction_type: "DIVIDEND", amount: "2.55" }), { payload: { transaction_type: "DIVIDEND", trade_date: "2026-12-01", amount: "2.55", instrument_id: "i" } });
assert.deepEqual(built({ transaction_type: "FEE", amount: "4" }), { payload: { transaction_type: "FEE", trade_date: "2026-12-01", amount: "4" } });
assert.deepEqual(built({ transaction_type: "SPLIT", split_new: "3", split_old: "1" }), { payload: { transaction_type: "SPLIT", trade_date: "2026-12-01", instrument_id: "i", split_new: 3, split_old: 1 } });
for (const over of [{ split_new: "3" }, { split_new: "1.5", split_old: "1" }, { split_new: "2", split_old: "2" }, { split_new: "100001", split_old: "1" }]) assert.ok("error" in built({ transaction_type: "SPLIT", ...over }));
assert.ok("error" in built({ transaction_type: "DIVIDEND", amount: "1", instrument_id: "" }));
assert.match(refusalText("split_without_a_holding:abc"), /nothing to split/);
assert.match(reasonLabel("MISSING_USER_VALUATION:a"), /price/);
assert.match(reasonLabel("PRICES_OF_DIFFERENT_DAYS"), /same day/);
// the preview is exact and follows the ledger: the fee is added to a purchase and taken from a sale
assert.equal(tradeTotal("BUY", "10", "150.25", "1.50"), "1504.0000000000000000");
assert.equal(tradeTotal("SELL", "7", "170.333", "1.25"), "1191.0810000000000000");
assert.equal(tradeTotal("BUY", "0.00000001", "0.00000001", ""), "0.0000000000000001");
for (const bad of [["BUY", "", "1", ""], ["BUY", "0", "1", ""], ["BUY", "1", "1e3", ""], ["SELL", "1", "1", "2"], ["BUY", "1", "1", "-1"]]) assert.equal(tradeTotal(...bad), null, bad.join());
assert.match(refusalText("sell_exceeds_held_quantity:abc"), /did not hold that many/);
assert.match(refusalText("insufficient_cash_for_buy:abc", true), /later transaction depends/);
assert.equal(refusalText("some_new_rule"), "some new rule");
assert.match(refusalText([{ loc: [] }]), /not valid/);
assert.match(refusalText(undefined), /refused/);
console.log("personal portfolio contract tests passed");

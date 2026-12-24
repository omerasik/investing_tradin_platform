/* eslint-disable @typescript-eslint/no-require-imports -- Checks of the price alerts answer, loaded through the TypeScript transpiler. */
const assert = require("node:assert/strict");
const fs = require("node:fs");
const path = require("node:path");
const ts = require("typescript");

require.extensions[".ts"] = (module, file) => module._compile(
  ts.transpileModule(fs.readFileSync(file, "utf8"), { compilerOptions: { target: ts.ScriptTarget.ES2022, module: ts.ModuleKind.CommonJS, esModuleInterop: true } }).outputText, file);
const { alertRefusal, typedLevel, validatePriceAlerts } = require(path.join(__dirname, "..", "app/lib/price-alerts.ts"));
const { attentionText } = require(path.join(__dirname, "..", "app/lib/daily-summary.ts"));

const waiting = {
  alert_id: "a", instrument_id: "US:XNAS:FICT", symbol: "FICT", direction: "ABOVE", level: "40", level_now: "40", currency: "USD", set_at: "2026-12-16T23:00:00Z", state: "WAITING",
  reason: null, reached_day: null, reached_close: null, reached_at: null, last_close: "30.5", checked_until: "2026-12-24", days_without_price: 0,
};
const reached = { ...waiting, alert_id: "b", state: "REACHED", reached_day: "2026-12-18", reached_close: "40", reached_at: "2026-12-18T21:00:00Z" };
const unchecked = { ...waiting, alert_id: "c", state: "NOT_CHECKED", reason: "SHARE_PRICES_NOT_READABLE", level_now: null, last_close: null, checked_until: null };
const reason = (alerts, more) => { const result = validatePriceAlerts({ version: "personal-price-alerts-v1", alerts, ...more }); return result.ok ? "ok" : result.reason; };

assert.equal(reason([waiting, reached, unchecked]), "ok");
assert.equal(reason([]), "ok");
for (const [alerts, expected] of [
  [null, "PRICE_ALERTS_BODY_INVALID"], [[{ ...waiting, level: 40 }], "PRICE_ALERT_INVALID"], [[{ ...waiting, direction: "UP" }], "PRICE_ALERT_INVALID"], [[{ ...waiting, state: "FIRED" }], "PRICE_ALERT_INVALID"],
  [[{ ...waiting, checked_until: null }], "PRICE_ALERT_INVALID"], [[{ ...waiting, reached_day: "2026-12-18" }], "PRICE_ALERT_WITHOUT_ITS_DAY"], [[{ ...reached, reached_day: null }], "PRICE_ALERT_WITHOUT_ITS_DAY"],
  [[{ ...reached, reached_close: "39" }], "PRICE_ALERT_REACHED_BY_A_WRONG_CLOSE"], [[{ ...reached, direction: "BELOW", reached_close: "41" }], "PRICE_ALERT_REACHED_BY_A_WRONG_CLOSE"],
  [[{ ...unchecked, reason: null }], "PRICE_ALERT_WITHOUT_A_REASON"], [[waiting, waiting], "PRICE_ALERT_TWICE"],
]) assert.equal(reason(alerts), expected);
assert.equal(reason([], { version: "x" }), "PRICE_ALERTS_VERSION_UNSUPPORTED");
assert.deepEqual([" 150.50 ", "150,5", "0", "-1", "1e3", "1,500", "1.500,00", "", "abc"].map(typedLevel), ["150.50", "150.5", null, null, null, null, null, null, null]);
assert.match(alertRefusal("level_is_the_last_close"), /higher or a lower/);
const entry = (kind, subject, count = 1) => attentionText({ key: "k", kind, subject, severity: "WARNING", since: "", count, evidence_table: "t", evidence_id: "i" });
assert.deepEqual(entry("PRICE_REACHED", "FICT BELOW 35 USD 34.5"), { title: "FICT reached your price", detail: "It closed at 34.50 USD; you asked for 35.00 or lower", href: "/watchlist#price-alerts" });
assert.equal(entry("PRICE_ALERTS_NOT_CHECKED", "ACME FICT", 3).detail, "No usable recorded price for ACME, FICT");
console.log("price alerts: ok");

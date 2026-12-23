import { isObj } from "./rebalance";
import { measures, percentOf, type StrategyTest } from "./strategy-builder";
import { count, type Checked } from "./trade-journal";

/** Saved strategy tests: what was tried, what came out and what the reader decided. The result is the server's own. */
export const LOG_VERSION = "strategy-log-v1";
export const LOG_PAGE_SIZE = 50;

export type Verdict = "REJECTED" | "KEPT";
export type TestRevision = {
  test_id: string; revision: number; status: "OPEN" | "CLOSED" | "VOIDED"; name: string; verdict: Verdict | null; reason: string | null;
  next_question: string | null; void_reason: string | null; recorded_at: string;
};
export type SavedResult = Pick<StrategyTest, "authority" | "words" | "chosen" | "build" | "build_hold" | "check" | "check_hold" | "notes" | "data" | "strategy_hash" | "variant_hash"> & { versions: number };
export type SavedTest = TestRevision & { tested_at: string; request: Record<string, unknown>; result: SavedResult; earlier_tests_on_check: number | null };
export type StrategyLog = { total: number; rejected: number; kept: number; offset: number; limit: number; tests: SavedTest[] };
export type SavedTestHistory = { test: SavedTest; revisions: TestRevision[] };
export type FoundTests = { total: number; tests: SavedTest[] };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const isUuid = (text: string): boolean => UUID.test(text);
export const testHref = (id: string): string => `/strategy-lab/saved/${id}`;
const optional = (value: unknown) => value === null || typeof value === "string";

function badRevision(row: unknown): string | null {
  if (!isObj(row) || !isUuid(String(row.test_id)) || !Number.isInteger(row.revision) || typeof row.recorded_at !== "string") return "TEST_IDENTITY_INVALID";
  if (typeof row.name !== "string" || !row.name || !optional(row.next_question) || !optional(row.void_reason)) return "TEST_TEXT_INVALID";
  if (![null, "REJECTED", "KEPT"].includes(row.verdict as null) || (row.verdict === null) !== (row.reason === null) || !optional(row.reason)) return "TEST_DECISION_INVALID";
  if (row.status !== "VOIDED" && row.status !== (row.verdict === null ? "OPEN" : "CLOSED")) return "TEST_STATE_INVALID";
  return null;
}

function badTest(row: unknown): string | null {
  const problem = badRevision(row);
  if (problem || !isObj(row)) return problem ?? "TEST_IDENTITY_INVALID";
  const { result } = row;
  if (!isObj(result) || !isObj(result.data) || !isObj(result.words) || !isObj(result.chosen) || !isObj(row.request) || typeof row.tested_at !== "string") return "TEST_BODY_INVALID";
  if (result.authority !== "RESEARCH_ONLY") return "TEST_CLAIMS_AUTHORITY";
  if (!measures(result.build) || !measures(result.build_hold) || !count(result.versions) || !Array.isArray(result.notes)) return "TEST_RESULT_INVALID";
  if (result.check === null ? result.check_hold !== null : !measures(result.check) || !measures(result.check_hold)) return "TEST_CHECK_INVALID";
  // How often the check prices had been used is known exactly when there is a check.
  if ((row.earlier_tests_on_check === null) !== (result.check === null) || (row.earlier_tests_on_check !== null && !count(row.earlier_tests_on_check))) return "TEST_USE_INVALID";
  return null;
}

export function validateStrategyLog(body: unknown): Checked<StrategyLog> {
  if (!isObj(body) || body.version !== LOG_VERSION || !Array.isArray(body.tests)) return { ok: false, reason: "LOG_VERSION_UNSUPPORTED" };
  if (![body.total, body.rejected, body.kept, body.offset, body.limit].every(count) || Number(body.rejected) + Number(body.kept) > Number(body.total)) return { ok: false, reason: "LOG_BODY_INVALID" };
  const problem = (body.tests as unknown[]).map(badTest).find(Boolean);
  return problem ? { ok: false, reason: problem } : { ok: true, value: body as unknown as StrategyLog };
}

export function validateSavedTest(body: unknown): Checked<SavedTestHistory> {
  if (!isObj(body) || body.version !== LOG_VERSION || !Array.isArray(body.revisions) || body.revisions.length === 0) return { ok: false, reason: "HISTORY_BODY_INVALID" };
  const problem = badTest(body.test) ?? (body.revisions as unknown[]).map(badRevision).find(Boolean);
  if (problem) return { ok: false, reason: problem };
  if ((body.revisions as TestRevision[]).some((row, index) => row.revision !== index + 1)) return { ok: false, reason: "HISTORY_HAS_A_GAP" };
  return { ok: true, value: body as unknown as SavedTestHistory };
}

/** Saved tests that already tried one of these versions. "UNREADABLE" is never shown as "none". */
export async function findSavedTests(strategy: unknown): Promise<FoundTests | "UNREADABLE"> {
  try {
    const response = await fetch("/api/strategy-log/find", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ strategy }) });
    if (response.status === 422) return { total: 0, tests: [] }; // incomplete rules: the test itself names what is missing
    const body: unknown = await response.json();
    return response.ok && isObj(body) && count(body.total) && Array.isArray(body.tests) && body.tests.every((row) => badTest(row) === null) ? (body as unknown as FoundTests) : "UNREADABLE";
  } catch { return "UNREADABLE"; }
}

export const VERDICTS = [["", "Not decided"], ["REJECTED", "Rejected"], ["KEPT", "Worth following up"]] as const;
export const verdictWord = (verdict: Verdict | null): string => VERDICTS.find(([id]) => id === (verdict ?? ""))?.[1] ?? "Not decided";

export type DecisionForm = { name: string; verdict: string; reason: string; next_question: string };
/** What is still missing before the decision can be sent. The server checks it again. */
export function decisionProblems(form: DecisionForm): Partial<Record<keyof DecisionForm, string>> {
  return {
    ...(form.name.trim() ? {} : { name: "Enter a name." }),
    ...(form.verdict && !form.reason.trim() ? { reason: "Say why. It is what you will want to know later." } : {}),
    ...(!form.verdict && form.reason.trim() ? { verdict: "Choose a decision for this reason, or clear the reason." } : {}),
  };
}
export const decisionBody = (form: DecisionForm) => ({ name: form.name.trim(), verdict: form.verdict || null, reason: form.reason.trim() || null, next_question: form.next_question.trim() || null });

const REFUSALS: Record<string, string> = {
  candles_changed_since_the_test: "The prices changed since this test. Run it again, then save.",
  test_changed_since_it_was_read: "This test was changed in another window. Reload the page.",
  test_was_removed: "This test was removed. Reload the page.",
  strategy_log_is_full: "The log is full.",
};
export function logRefusal(detail: unknown): string {
  if (typeof detail !== "string") return "The request was refused.";
  return REFUSALS[detail] ?? detail.replaceAll("_", " ");
}

/** Exits, size, costs and amount of the saved version, in words. What was not used is left out; costs always show, also when 0. */
export function settingsOf(test: SavedTest): [string, string][] {
  const { strategy, costs, capital, check_percent } = test.request;
  if (!isObj(strategy) || !isObj(strategy.exits) || !isObj(strategy.sizing) || !isObj(costs)) return [];
  const { exits, sizing } = strategy; const chosen = test.result.chosen;
  const value = (raw: unknown): string | null => (typeof raw !== "string" ? null : raw.startsWith("$") ? chosen[raw.slice(1)] ?? null : raw);
  const share = value(sizing.fraction); const pause = value(strategy.cooldown_bars);
  const rows: [string, string | null, string][] = [
    ["Stop loss", value(exits.stop_loss_percent), "%"], ["Profit target", value(exits.take_profit_percent), "%"], ["Trailing stop", value(exits.trailing_stop_percent), "%"],
    ["Longest holding time", value(exits.max_holding_bars), " candles"], ["Pause after a trade", pause === "0" ? null : pause, " candles"],
    ["Part of the account per trade", share === null ? null : percentOf(share), "%"], ["Loss at the stop", value(sizing.risk_percent), "% of the account"],
    ["Starting amount", value(capital), ""], ["Kept for the check", value(check_percent), "%"],
    ["Fee per trade", value(costs.fee_percent), "%"], ["Half the spread", value(costs.half_spread_percent), "%"], ["Slippage", value(costs.slippage_percent), "%"],
    ["Yearly cost of holding", value(costs.long_carry_percent_per_year), "%"], ["Yearly cost of a short", strategy.short_entry === null ? null : value(costs.short_carry_percent_per_year), "%"],
  ];
  return rows.flatMap(([label, text, unit]) => (text === null ? [] : [[label, `${text}${unit}`] as [string, string]]));
}

/** What the check of a saved test is worth. */
export function checkWords(test: SavedTest): string {
  const earlier = test.earlier_tests_on_check;
  if (earlier === null) return "No check part was kept.";
  if (earlier === 0) return "No other saved test had used the check prices before. Tests you did not save are not known here.";
  return `${earlier} earlier saved ${earlier === 1 ? "test" : "tests"} with other rules had already used prices of this check. The more often they are used, the less a good check proves.`;
}

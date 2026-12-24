import type { MarketsTest } from "./market-strategies";
import { dec, isObj } from "./rebalance";
import { measures, percentOf, ruleWords, signalOf, type Measures, type StrategyTest } from "./strategy-builder";
import { count, type Checked } from "./trade-journal";

/** Saved strategy tests on one market or on several: what was tried, what came out and what the reader decided. The result is the server's own. */
export const LOG_VERSION = "strategy-log-v1";
export const LOG_PAGE_SIZE = 50;

export type Verdict = "REJECTED" | "KEPT";
export type TestRevision = {
  test_id: string; revision: number; status: "OPEN" | "CLOSED" | "VOIDED"; name: string; verdict: Verdict | null; reason: string | null;
  next_question: string | null; void_reason: string | null; recorded_at: string;
};
export type OneMarket = Pick<StrategyTest, "authority" | "words" | "chosen" | "build" | "build_hold" | "check" | "check_hold" | "notes" | "data" | "strategy_hash" | "variant_hash"> & { versions: number; kind?: undefined };
export type SeveralMarkets = Pick<MarketsTest, "authority" | "kind" | "words" | "build" | "build_simple" | "check" | "check_simple" | "notes" | "data" | "strategy_hash" | "luck"> & {
  markets: Pick<MarketsTest["markets"][number], "name" | "series" | "tier_ceiling" | "net" | "trades">[];
};
export type SavedTest = TestRevision & {
  tested_at: string; request: Record<string, unknown>; result: OneMarket | SeveralMarkets; earlier_tests_on_check: number | null; luck_with_tries: { tries: number; chance: string } | null;
};
export type StrategyLog = { total: number; rejected: number; kept: number; offset: number; limit: number; tests: SavedTest[] };
export type SavedTestHistory = { test: SavedTest; revisions: TestRevision[] };
export type FoundTests = { total: number; tests: SavedTest[] };

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;
export const isUuid = (text: string): boolean => UUID.test(text);
export const testHref = (id: string): string => `/strategy-lab/saved/${id}`;
/** The names of the tested markets. */
export const marketsOf = ({ result }: Pick<SavedTest, "result">): string => (result.kind ? result.markets.map((item) => item.name).join(", ") : result.data.market);
export const isGenerated = ({ result }: Pick<SavedTest, "result">): boolean => (result.kind ? result.markets.some((item) => item.tier_ceiling === "T0_SYNTHETIC") : result.data.tier_ceiling === "T0_SYNTHETIC");
/** Both parts next to what the same money would have done without the rules. */
export const partsOf = ({ result }: Pick<SavedTest, "result">): { other: string; build: Measures; build_hold: Measures; check: Measures | null; check_hold: Measures | null } => (result.kind
  ? { other: "Equal parts", build: result.build, build_hold: result.build_simple, check: result.check, check_hold: result.check_simple }
  : { other: "Buy and hold", build: result.build, build_hold: result.build_hold, check: result.check, check_hold: result.check_hold });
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
  if (!isObj(result) || !isObj(result.data) || !isObj(result.words) || !isObj(row.request) || typeof row.tested_at !== "string") return "TEST_BODY_INVALID";
  if (result.authority !== "RESEARCH_ONLY") return "TEST_CLAIMS_AUTHORITY";
  const several = result.kind === "rotation" || result.kind === "pair";
  if (several ? !Array.isArray(result.markets) || result.markets.length < 2 || !result.markets.every((item) => isObj(item) && typeof item.name === "string" && dec(item.net)) : result.kind !== undefined || !isObj(result.chosen) || !count(result.versions)) return "TEST_KIND_INVALID";
  const [hold, checkHold] = several ? [result.build_simple, result.check_simple] : [result.build_hold, result.check_hold];
  if (!measures(result.build) || !measures(hold) || !Array.isArray(result.notes)) return "TEST_RESULT_INVALID";
  if (result.check === null ? checkHold !== null : !measures(result.check) || !measures(checkHold)) return "TEST_CHECK_INVALID";
  // A chance is only worth something together with the number of tries.
  const luck = row.luck_with_tries;
  if (several && result.luck !== null ? !isObj(luck) || !count(luck.tries) || !luck.tries || !dec(luck.chance) : luck !== null) return "TEST_LUCK_INVALID";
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
  if (!isObj(strategy) || !isObj(costs)) return [];
  if (test.result.kind) return marketSettings(strategy, costs, capital, check_percent, test.result.words);
  if (!isObj(strategy.exits) || !isObj(strategy.sizing)) return [];
  const { exits, sizing } = strategy; const chosen = test.result.chosen;
  const value = (raw: unknown): string | null => (typeof raw !== "string" ? null : raw.startsWith("$") ? chosen[raw.slice(1)] ?? null : raw);
  const share = value(sizing.fraction); const pause = value(strategy.cooldown_bars);
  const rows: [string, string | null, string][] = [
    ["Stop loss", value(exits.stop_loss_percent), "%"], ["Profit target", value(exits.take_profit_percent), "%"], ["Trailing stop", value(exits.trailing_stop_percent), "%"],
    ["Longest holding time", value(exits.max_holding_bars), " candles"], ["Pause after a trade", pause === "0" ? null : pause, " candles"],
    ["Part of the account per trade", share === null ? null : percentOf(share), "%"], ["Loss at the stop", value(sizing.risk_percent), "% of the account"],
    ...moneyRows(costs, capital, check_percent, strategy.short_entry !== null),
  ];
  return worded(rows);
}

type Row = [string, string | null, string];
const plain = (raw: unknown): string | null => (typeof raw === "string" ? raw : null);
const worded = (rows: Row[]): [string, string][] => rows.flatMap(([label, text, unit]) => (text === null ? [] : [[label, `${text}${unit}`] as [string, string]]));
const moneyRows = (costs: Record<string, unknown>, capital: unknown, check: unknown, shorts: boolean): Row[] => [
  ["Starting amount", plain(capital), ""], ["Kept for the check", plain(check), "%"],
  ["Fee per trade", plain(costs.fee_percent), "%"], ["Half the spread", plain(costs.half_spread_percent), "%"], ["Slippage", plain(costs.slippage_percent), "%"],
  ["Yearly cost of holding", plain(costs.long_carry_percent_per_year), "%"], ["Yearly cost of a short", shorts ? plain(costs.short_carry_percent_per_year) : null, "%"],
];

function marketSettings(strategy: Record<string, unknown>, costs: Record<string, unknown>, capital: unknown, check: unknown, words: SeveralMarkets["words"]): [string, string][] {
  const part = (raw: unknown): Record<string, unknown> => (isObj(raw) ? raw : {});
  const pair = strategy.kind === "pair"; const { long, short } = strategy; const score = part(strategy.score); const signal = part(part(strategy.features)[String(score.feature)]);
  const offset = plain(part(strategy.rebalance).offset_bars); const weighting = part(strategy.weighting);
  const side = (raw: unknown, held: string): Row[] => (isObj(raw) ? [[held, plain(raw.count), raw.count === "1" ? " market" : " markets"], [`${held} down to rank`, plain(raw.keep), ""]] : []);
  const rules: Row[] = pair ? [
    ["Candles for the usual ratio", plain(strategy.length), ""], ["Open at a distance of", plain(strategy.enter_at), " standard deviations"], ["Close at a distance of", plain(strategy.leave_at), ""],
    ["Give up at a distance of", plain(strategy.give_up_at), ""], ["Longest holding time", plain(strategy.max_holding_bars), " candles"],
  ] : [
    ["Ranked by", signalOf(String(signal.kind))?.label ?? plain(signal.kind), ""], ["Over", plain(signal.length), " candles"], ["Buys the markets with", score.prefer === "lowest" ? "the lowest rank" : "the highest rank", ""],
    ...side(long, "Held"), ["Buys only while", words.long ? ruleWords(words.long, {}) : null, ""], ...side(short, "Sold short"), ["Sells short only while", words.short ? ruleWords(words.short, {}) : null, ""],
    ["Candles between two decisions", plain(part(strategy.rebalance).every_bars), ""], ["First decision after", offset === "0" ? null : offset, " candles"],
    ["Fewest markets to rank", plain(strategy.minimum_markets), ""], ["Money for each market", weighting.kind === "equal" ? "The same" : `Less for restless ones, over ${plain(weighting.length)} candles`, ""],
  ];
  const invested = plain(strategy.invested);
  return worded([...rules, ["Part of the account invested", invested === null ? null : percentOf(invested), "%"], ...moneyRows(costs, capital, check, pair || isObj(short))]);
}

/** What the check of a saved test is worth. */
export function checkWords(test: SavedTest): string {
  const earlier = test.earlier_tests_on_check;
  if (earlier === null) return "No check part was kept.";
  if (earlier === 0) return "No other saved test had used the check prices before. Tests you did not save are not known here.";
  return `${earlier} earlier saved ${earlier === 1 ? "test" : "tests"} with other rules had already used prices of this check. The more often they are used, the less a good check proves.`;
}

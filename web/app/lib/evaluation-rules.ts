import { dec, isObj } from "./rebalance";
import { texts } from "./strategy-builder";

/** A saved test under the rules of a trading evaluation: turns the form into the server's rulebook and checks the answer. Nothing is calculated here. */

export const NO_RULE = "NOT_IN_RULEBOOK";
const CENTS = "0.01"; // the smallest unit of money; the page says so

type Answered = "" | "YES" | "NO";
export type RulesForm = Record<
  "test_id" | "days" | "firm" | "program" | "document_url" | "document_version" | "retrieved_on" | "initial_balance" | "currency" | "time_zone" | "daily_reset_local_time"
  | "daily_loss_amount" | "daily_loss_reference" | "drawdown_amount" | "drawdown_kind" | "target_amount" | "best_day_share_percent" | "minimum_trading_days" | "maximum_leverage" | "allowed_instruments" | "news" | "weekend", string>
  & Record<"touching" | "has_daily_loss" | "daily_loss_open" | "has_drawdown" | "drawdown_open" | "peak_open" | "drawdown_lock" | "has_target" | "target_open" | "has_best_day" | "has_minimum_days" | "has_leverage" | "has_markets", Answered>
  & { source: "" | "FICTIONAL_FIXTURE" | "FIRM_PUBLISHED_DOCUMENT" };

/** Nothing about a firm is filled in: every rule is the reader's own answer. */
export function emptyRulesForm(testId = ""): RulesForm {
  return {
    test_id: testId, days: "", source: "", firm: "", program: "", document_url: "", document_version: "", retrieved_on: "", initial_balance: "", currency: "", time_zone: "", daily_reset_local_time: "", touching: "",
    has_daily_loss: "", daily_loss_amount: "", daily_loss_reference: "", daily_loss_open: "", has_drawdown: "", drawdown_amount: "", drawdown_kind: "", drawdown_open: "", peak_open: "", drawdown_lock: "",
    has_target: "", target_amount: "", target_open: "", has_best_day: "", best_day_share_percent: "", has_minimum_days: "", minimum_trading_days: "", has_leverage: "", maximum_leverage: "", has_markets: "", allowed_instruments: "", news: "", weekend: "",
  };
}

/** The form as the request body. What is not answered is sent as missing, so that the server asks for it by name. */
export function buildRulesRequest(form: RulesForm): Record<string, unknown> {
  const text = (typed: string) => typed.trim() || undefined;
  const basis = (open: Answered) => (open === "" ? undefined : open === "YES" ? "EQUITY" : "BALANCE");
  const rule = (has: Answered, value: unknown) => (has === "" ? undefined : has === "NO" ? NO_RULE : value);
  const fixed = form.drawdown_kind === "STATIC"; // a limit that never moves follows no highest value and has nothing to stop
  return {
    test_id: text(form.test_id), days: text(form.days),
    source: form.source === "FIRM_PUBLISHED_DOCUMENT"
      ? { kind: form.source, firm: text(form.firm), program: text(form.program), document_url: text(form.document_url), document_version: text(form.document_version), retrieved_on: text(form.retrieved_on) }
      : { kind: form.source || undefined },
    rules: {
      currency: text(form.currency)?.toUpperCase(), initial_balance: text(form.initial_balance), money_quantum: CENTS, time_zone: text(form.time_zone), daily_reset_local_time: text(form.daily_reset_local_time),
      limit_comparison: form.touching === "" ? undefined : form.touching === "YES" ? "BREACH_AT_OR_BELOW_FLOOR" : "BREACH_BELOW_FLOOR",
      daily_loss: rule(form.has_daily_loss, { amount: text(form.daily_loss_amount), reference: text(form.daily_loss_reference), measured_on: basis(form.daily_loss_open) }),
      maximum_drawdown: rule(form.has_drawdown, {
        amount: text(form.drawdown_amount), kind: text(form.drawdown_kind), measured_on: basis(form.drawdown_open), peak_basis: fixed ? "BALANCE" : basis(form.peak_open),
        lock: fixed ? "NO_LOCK" : form.drawdown_lock === "" ? undefined : form.drawdown_lock === "YES" ? "LOCK_AT_INITIAL_BALANCE" : "NO_LOCK",
      }),
      profit_target: rule(form.has_target, { amount: text(form.target_amount), measured_on: basis(form.target_open) }),
      best_day_share_percent: rule(form.has_best_day, text(form.best_day_share_percent)),
      minimum_trading_days: rule(form.has_minimum_days, text(form.minimum_trading_days)), maximum_leverage: rule(form.has_leverage, text(form.maximum_leverage)),
      allowed_instruments: rule(form.has_markets, form.allowed_instruments.split(",").map((name) => name.trim()).filter(Boolean)),
      news_event_restriction: text(form.news), weekend_restriction: text(form.weekend),
    },
  };
}

export const OUTCOMES = [
  ["TARGET_REACHED", "Target reached"], ["MAXIMUM_DRAWDOWN", "Total loss limit broken"], ["DAILY_LOSS", "Daily loss limit broken"], ["MAXIMUM_LEVERAGE", "Leverage limit broken"],
  ["ACCOUNT_LOST", "Account lost"], ["STILL_OPEN", "Still open at the end"], ["UNRESOLVED", "Undecided"],
] as const;
export type Outcome = (typeof OUTCOMES)[number][0];
const NAMES: readonly string[] = OUTCOMES.map(([name]) => name);
export type Reading = { counts: Record<Outcome, number>; shares: Record<Outcome, string>; typical_days: Record<Outcome, number | null> };
type Attempt = { outcome: Outcome; days: number | null };
export type RulesPart = {
  name: "build" | "check"; from: string; to: string; first_days: number; separate_windows: number; readings: { at_closes: Reading; inside_candles: Reading };
  attempts: { started_at: string; at_closes: Attempt; inside_candles: Attempt }[];
};
export type RulesTest = {
  authority: string; days: number; every: number; parts: RulesPart[]; notes: string[]; limitations: string[]; variant_hash: string; data: { market: string; timeframe: string; tier_ceiling: string };
  rulebook: { firm: string; program: string; content_hash: string; fictional: boolean; source: { document_url: string | null; document_version: string | null; retrieved_on: string | null }; rules: Record<string, unknown> };
};

const reading = (value: unknown, days: number): boolean => isObj(value) && isObj(value.counts) && isObj(value.shares) && isObj(value.typical_days)
  && NAMES.every((name) => Number.isInteger((value.counts as Record<string, unknown>)[name]) && dec((value.shares as Record<string, unknown>)[name]))
  && NAMES.reduce((sum, name) => sum + Number((value.counts as Record<string, unknown>)[name]), 0) === days;
const attempt = (value: unknown): boolean => isObj(value) && NAMES.includes(String(value.outcome)) && (value.days === null || Number.isInteger(value.days));

/** Refuses an answer that is not research only, is for other days or another kind of rules, whose numbers do not add up, or that lacks its limits. */
export function validateRulesTest(body: unknown, asked: { days: string; fictional: boolean }): { ok: true; value: RulesTest } | { ok: false; reason: string } {
  const no = (reason: string) => ({ ok: false as const, reason });
  if (!isObj(body) || !isObj(body.rulebook) || !isObj(body.rulebook.source) || !isObj(body.data) || !Array.isArray(body.parts)) return no("RULES_BODY_INVALID");
  if (body.authority !== "RESEARCH_ONLY") return no("RULES_CLAIM_AUTHORITY");
  if (body.days !== Number(asked.days) || body.rulebook.fictional !== asked.fictional || !Number.isInteger(body.every)) return no("RULES_OF_ANOTHER_REQUEST");
  if (!asked.fictional && !String(body.rulebook.source.document_url).startsWith("https://")) return no("RULES_WITHOUT_A_DOCUMENT");
  const names = body.parts.map((part) => (isObj(part) ? part.name : null)).join();
  if (names !== "build" && names !== "build,check") return no("RULES_PARTS_INVALID");
  for (const part of body.parts as Record<string, unknown>[]) {
    const { readings, attempts, first_days: days } = part;
    if (!isObj(readings) || typeof days !== "number" || days < 1 || !Number.isInteger(part.separate_windows) || !reading(readings.at_closes, days) || !reading(readings.inside_candles, days)) return no("RULES_RESULT_INVALID");
    if (!Array.isArray(attempts) || !attempts.every((item) => isObj(item) && typeof item.started_at === "string" && attempt(item.at_closes) && attempt(item.inside_candles))) return no("RULES_DAYS_INVALID");
  }
  if (!texts(body.notes) || !texts(body.limitations) || !body.limitations.length) return no("RULES_LIMITATIONS_MISSING");
  return { ok: true, value: body as unknown as RulesTest };
}

/** The two readings of one outcome, the smaller first; one value when they agree. */
export function shareRange(part: RulesPart, outcome: Outcome): [string] | [string, string] {
  const a = part.readings.at_closes.shares[outcome]; const b = part.readings.inside_candles.shares[outcome];
  return a === b ? [a] : Number(a) < Number(b) ? [a, b] : [b, a];
}

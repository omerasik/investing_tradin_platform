import { buildRulesRequest, emptyRulesForm, NO_RULE, type RulesForm } from "./evaluation-rules";
import { isObj } from "./rebalance";
import { isUuid } from "./strategy-log";
import type { Checked } from "./trade-journal";

/** Rules of evaluations the reader saved. Picking them only fills the form in: a calculation still sends and checks every rule. */
export const RULEBOOK_LOG_VERSION = "prop-firm-rulebook-log-v1";

export type SavedRules = { rulebook_id: string; revision: number; name: string; source: Record<string, unknown>; rules: Record<string, unknown>; recorded_at: string };
export type Rulebook = { rulebook_id: string; versions: SavedRules[] };

export function badSavedRules(row: unknown): boolean {
  return !isObj(row) || !isUuid(String(row.rulebook_id)) || !Number.isInteger(row.revision) || typeof row.name !== "string" || !row.name
    || typeof row.recorded_at !== "string" || !isObj(row.source) || !isObj(row.rules);
}

export function validateRulebooks(body: unknown): Checked<Rulebook[]> {
  if (!isObj(body) || body.version !== RULEBOOK_LOG_VERSION || !Array.isArray(body.rulebooks)) return { ok: false, reason: "RULEBOOKS_VERSION_UNSUPPORTED" };
  for (const book of body.rulebooks as unknown[]) {
    if (!isObj(book) || !Array.isArray(book.versions) || !book.versions.length || book.versions.some(badSavedRules)) return { ok: false, reason: "RULEBOOK_INVALID" };
    const versions = book.versions as SavedRules[];
    if (versions.some((row, index) => row.rulebook_id !== book.rulebook_id || row.revision !== versions[0].revision - index)) return { ok: false, reason: "RULEBOOK_VERSIONS_INVALID" };
  }
  return { ok: true, value: body.rulebooks as Rulebook[] };
}

/** The list with a version that was just saved, until the page has read the list again. */
export function withSaved(books: Rulebook[], row: SavedRules): Rulebook[] {
  const book = books.find((item) => item.rulebook_id === row.rulebook_id);
  if (book && row.revision <= book.versions[0].revision) return books;
  return [{ rulebook_id: row.rulebook_id, versions: [row, ...(book?.versions ?? [])] }, ...books.filter((item) => item !== book)];
}

/** What the form would save: where the rules come from and the rules, without test and days. */
export function typedRules(form: RulesForm): { source: unknown; rules: unknown } {
  const { source, rules } = JSON.parse(JSON.stringify(buildRulesRequest(form))) as { source: unknown; rules: unknown };
  return { source, rules };
}

/** The same text for the same content, whatever the order of the keys and whether a count is a number or typed text. */
function same(value: unknown): string {
  if (Array.isArray(value)) return `[${value.map(same).sort().join()}]`;
  if (isObj(value)) return `{${Object.keys(value).sort().map((key) => `${key}:${same(value[key])}`).join()}}`;
  return JSON.stringify(typeof value === "number" ? String(value) : value);
}
export const sameRules = (form: RulesForm, saved: SavedRules): boolean => same(typedRules(form)) === same({ source: saved.source, rules: saved.rules });

/** Saved rules as the answers of the form; test and days stay. ``null`` when the form cannot express them exactly. */
export function formOfSaved(saved: SavedRules, form: Pick<RulesForm, "test_id" | "days">): RulesForm | null {
  const { source, rules } = saved;
  const text = (value: unknown) => (typeof value === "string" || typeof value === "number" ? String(value) : "");
  const part = (name: string) => (isObj(rules[name]) ? (rules[name] as Record<string, unknown>) : {});
  const has = (name: string) => (rules[name] === NO_RULE ? "NO" : "YES") as "YES" | "NO";
  const typed = (name: string) => (rules[name] === NO_RULE ? "" : text(rules[name]));
  const open = (value: unknown) => (value === "EQUITY" ? "YES" : value === "BALANCE" ? "NO" : "") as "" | "YES" | "NO";
  const daily = part("daily_loss"); const total = part("maximum_drawdown"); const target = part("profit_target"); const fixed = total.kind === "STATIC";
  const filled: RulesForm = {
    ...emptyRulesForm(form.test_id), days: form.days, source: text(source.kind) as RulesForm["source"], firm: text(source.firm), program: text(source.program),
    document_url: text(source.document_url), document_version: text(source.document_version), retrieved_on: text(source.retrieved_on),
    initial_balance: text(rules.initial_balance), currency: text(rules.currency), time_zone: text(rules.time_zone), daily_reset_local_time: text(rules.daily_reset_local_time),
    touching: rules.limit_comparison === "BREACH_AT_OR_BELOW_FLOOR" ? "YES" : rules.limit_comparison === "BREACH_BELOW_FLOOR" ? "NO" : "",
    has_daily_loss: has("daily_loss"), daily_loss_amount: text(daily.amount), daily_loss_reference: text(daily.reference), daily_loss_open: open(daily.measured_on),
    has_drawdown: has("maximum_drawdown"), drawdown_amount: text(total.amount), drawdown_kind: text(total.kind), drawdown_open: open(total.measured_on),
    peak_open: fixed ? "" : open(total.peak_basis), drawdown_lock: fixed ? "" : total.lock === "LOCK_AT_INITIAL_BALANCE" ? "YES" : total.lock === "NO_LOCK" ? "NO" : "",
    has_target: has("profit_target"), target_amount: text(target.amount), target_open: open(target.measured_on),
    // Saved before the question existed: it is asked now.
    has_best_day: "best_day_share_percent" in rules ? has("best_day_share_percent") : "", best_day_share_percent: typed("best_day_share_percent"),
    has_minimum_days: has("minimum_trading_days"), minimum_trading_days: typed("minimum_trading_days"), has_leverage: has("maximum_leverage"), maximum_leverage: typed("maximum_leverage"),
    has_markets: has("allowed_instruments"), allowed_instruments: Array.isArray(rules.allowed_instruments) ? rules.allowed_instruments.join(", ") : "",
    news: text(rules.news_event_restriction), weekend: text(rules.weekend_restriction),
  };
  return sameRules(filled, saved) ? filled : null;
}

const REFUSALS: Record<string, string> = {
  rulebook_changed_since_it_was_read: "These rules were changed in another window. Reload the page.",
  rulebook_was_removed: "These rules were removed. Reload the page.",
  rulebook_not_found: "These rules were removed. Reload the page.",
  rulebook_log_is_full: "There is no room for more rules. Remove some you no longer need.",
  rules_cannot_be_stored: "A text is too long or has a character that cannot be stored.",
};
export function savedRulesRefusal(detail: unknown): string {
  if (typeof detail !== "string") return "The request was refused.";
  return REFUSALS[detail] ?? detail.replaceAll("_", " ");
}

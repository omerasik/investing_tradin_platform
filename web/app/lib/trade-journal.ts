/**
 * The trade journal of the page: what the backend answers, checked before it is shown, and the form that
 * records or changes a trade. The server stays the authority for every rule; the form only names an
 * empty or malformed field before a request is sent. Pure, so that plain Node tests can load it.
 */
export const JOURNAL_VERSION = "personal-trade-journal-v1";
export const JOURNAL_PAGE_SIZE = 50;

export type JournalRevision = {
  trade_id: string; revision: number; status: "OPEN" | "CLOSED" | "VOIDED"; instrument_name: string; currency: string; direction: "LONG" | "SHORT";
  quantity: string; entry_date: string; entry_price: string; stop_price: string | null; setup: string | null; reason: string;
  exit_date: string | null; exit_price: string | null; fees: string | null; followed_plan: boolean | null; lesson: string | null;
  void_reason: string | null; recorded_at: string; planned_risk: string | null; net_result: string | null; r_multiple: string | null;
};
export type ListedTrade = JournalRevision & { changed_plan_fields: string[]; entered_after_the_end: boolean };
export type JournalGroup = {
  name: string | null; trades: number; winners: number; losers: number; net_result: string; average_result: string; win_rate: string;
  average_r: string | null; trades_with_stop: number;
};
export type JournalStatistics = JournalGroup & {
  currency: string; win_rate_low: string; win_rate_high: string; average_win: string | null; average_loss: string | null; profit_factor: string | null;
  largest_loss: string | null; drawdown: string; fees: string; first_exit: string; last_exit: string; plan_changed: number; entered_after_the_end: number;
  by_setup: JournalGroup[]; by_plan: JournalGroup[];
};
export type Journal = { total: number; open: number; offset: number; limit: number; trades: ListedTrade[]; statistics: JournalStatistics[] };

export type Checked<T> = { ok: true; value: T } | { ok: false; reason: string };
const DECIMAL = /^-?\d+(\.\d+)?$/;
export const CURRENCY = /^[A-Z]{3}$/;
export const DAY = /^\d{4}-\d{2}-\d{2}$/;
export const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
export const dec = (v: unknown, nullable = false) => (nullable && v === null) || (typeof v === "string" && DECIMAL.test(v));
export const count = (v: unknown) => Number.isInteger(v) && Number(v) >= 0;

function badRevision(row: unknown): string | null {
  if (!isObj(row) || typeof row.trade_id !== "string" || !Number.isInteger(row.revision) || typeof row.recorded_at !== "string") return "TRADE_IDENTITY_INVALID";
  if (!["OPEN", "CLOSED", "VOIDED"].includes(String(row.status)) || !["LONG", "SHORT"].includes(String(row.direction))) return "TRADE_STATE_INVALID";
  if (typeof row.instrument_name !== "string" || typeof row.currency !== "string" || !CURRENCY.test(row.currency) || typeof row.reason !== "string"
    || typeof row.entry_date !== "string" || !DAY.test(row.entry_date)) return "TRADE_TEXT_INVALID";
  if (!dec(row.quantity) || !dec(row.entry_price) || ["stop_price", "exit_price", "fees", "planned_risk", "net_result", "r_multiple"].some((k) => !dec(row[k], true))) return "TRADE_NUMBER_INVALID";
  // A result exists exactly when the trade has an exit, and R only when it also has a stop.
  if ((row.net_result === null) !== (row.exit_date === null) || (row.exit_price === null) !== (row.exit_date === null)) return "TRADE_RESULT_WITHOUT_EXIT";
  if ((row.r_multiple === null) !== (row.exit_date === null || row.stop_price === null)) return "TRADE_R_WITHOUT_STOP";
  if ((row.status === "OPEN" && row.exit_date !== null) || (row.status === "CLOSED" && row.exit_date === null)) return "TRADE_STATE_INVALID";
  return null;
}

function badGroup(group: unknown): boolean {
  return !isObj(group) || !(group.name === null || typeof group.name === "string") || ![group.trades, group.winners, group.losers, group.trades_with_stop].every(count)
    || Number(group.trades) < 1 || Number(group.winners) + Number(group.losers) > Number(group.trades)
    || !dec(group.net_result) || !dec(group.average_result) || !dec(group.win_rate) || !dec(group.average_r, true)
    || (group.average_r === null) !== (group.trades_with_stop === 0);
}

export function validateJournal(body: unknown): Checked<Journal> {
  if (!isObj(body) || body.version !== JOURNAL_VERSION || body.evidence_classification !== "USER_PROVIDED_UNVERIFIED") return { ok: false, reason: "JOURNAL_VERSION_UNSUPPORTED" };
  if (![body.total, body.open, body.offset, body.limit].every(count) || !Array.isArray(body.trades) || !Array.isArray(body.statistics)) return { ok: false, reason: "JOURNAL_BODY_INVALID" };
  for (const row of body.trades as unknown[]) {
    const problem = badRevision(row);
    if (problem) return { ok: false, reason: problem };
    if (!isObj(row) || !Array.isArray(row.changed_plan_fields) || typeof row.entered_after_the_end !== "boolean" || row.status === "VOIDED") return { ok: false, reason: "TRADE_STATE_INVALID" };
  }
  let closed = 0;
  for (const block of body.statistics as unknown[]) {
    if (badGroup(block) || !isObj(block) || typeof block.currency !== "string" || !CURRENCY.test(block.currency)
      || !dec(block.win_rate_low) || !dec(block.win_rate_high) || !dec(block.drawdown) || !dec(block.fees) || !count(block.plan_changed) || !count(block.entered_after_the_end)
      || !["average_win", "average_loss", "profit_factor", "largest_loss"].every((k) => dec(block[k], true)) || typeof block.first_exit !== "string" || typeof block.last_exit !== "string") return { ok: false, reason: "STATISTICS_INVALID" };
    for (const groups of [block.by_setup, block.by_plan]) {
      if (!Array.isArray(groups) || groups.some(badGroup)) return { ok: false, reason: "STATISTICS_GROUP_INVALID" };
      if (groups.reduce((sum: number, group: JournalGroup) => sum + group.trades, 0) !== block.trades) return { ok: false, reason: "STATISTICS_DO_NOT_ADD_UP" };
    }
    closed += Number(block.trades);
  }
  if (closed + Number(body.open) !== body.total) return { ok: false, reason: "STATISTICS_DO_NOT_COVER_THE_JOURNAL" };
  return { ok: true, value: body as unknown as Journal };
}

export function validateHistory(body: unknown): Checked<JournalRevision[]> {
  if (!isObj(body) || body.version !== JOURNAL_VERSION || !Array.isArray(body.revisions) || body.revisions.length === 0) return { ok: false, reason: "HISTORY_BODY_INVALID" };
  for (const [index, row] of (body.revisions as unknown[]).entries()) {
    const problem = badRevision(row);
    if (problem) return { ok: false, reason: problem };
    if ((row as JournalRevision).revision !== index + 1) return { ok: false, reason: "HISTORY_HAS_A_GAP" };
  }
  return { ok: true, value: body.revisions as JournalRevision[] };
}

export type JournalForm = {
  instrument_name: string; currency: string; direction: string; quantity: string; entry_date: string; entry_price: string; stop_price: string; setup: string; reason: string;
  state: string; exit_date: string; exit_price: string; fees: string; followed_plan: string; lesson: string;
};
export type JournalField = keyof JournalForm;
export const EMPTY_JOURNAL_FORM: JournalForm = {
  instrument_name: "", currency: "", direction: "", quantity: "", entry_date: "", entry_price: "", stop_price: "", setup: "", reason: "",
  state: "OPEN", exit_date: "", exit_price: "", fees: "", followed_plan: "", lesson: "",
};

export const trimmed = (text: string | null) => (text === null ? "" : text.includes(".") ? text.replace(/\.?0+$/, "") : text);

/** A saved trade as the form shows it; the numbers lose only zeros after the decimal point. */
export function formOf(row: JournalRevision): JournalForm {
  return {
    instrument_name: row.instrument_name, currency: row.currency, direction: row.direction, quantity: trimmed(row.quantity), entry_date: row.entry_date,
    entry_price: trimmed(row.entry_price), stop_price: trimmed(row.stop_price), setup: row.setup ?? "", reason: row.reason, state: row.exit_date ? "CLOSED" : "OPEN",
    exit_date: row.exit_date ?? "", exit_price: trimmed(row.exit_price), fees: trimmed(row.fees),
    followed_plan: row.followed_plan === null ? "" : row.followed_plan ? "YES" : "NO", lesson: row.lesson ?? "",
  };
}

export const NUMBER = /^\d{1,12}(\.\d{1,8})?$/;
export const positive = (text: string) => NUMBER.test(text) && /[1-9]/.test(text);

/** Which of two unsigned decimals is larger, without rounding: below zero when the first is smaller. */
export function compareDecimals(a: string, b: string): number {
  const parts = (text: string) => { const [whole, fraction = ""] = text.split("."); return BigInt(whole + fraction.padEnd(8, "0")); };
  const difference = parts(a) - parts(b);
  return difference < 0n ? -1 : difference > 0n ? 1 : 0;
}

/** The exact product of two unsigned decimals, or null when the journal cannot hold it (12 digits before the point, 8 after). */
export function multiplyDecimals(a: string, b: string): string | null {
  if (!/^\d+(\.\d+)?$/.test(a) || !/^\d+(\.\d+)?$/.test(b)) return null;
  const parts = (text: string) => { const [whole, fraction = ""] = text.split("."); return { digits: BigInt(whole + fraction), places: fraction.length }; };
  const [x, y] = [parts(a), parts(b)];
  const places = x.places + y.places;
  const digits = (x.digits * y.digits).toString().padStart(places + 1, "0");
  const product = trimmed(places ? `${digits.slice(0, -places)}.${digits.slice(-places)}` : digits);
  return positive(product) ? product : null;
}

const PLAN_NUMBERS = ["quantity", "entry_price", "stop_price"] as const;
export type PlannedTrade = Pick<JournalForm, "direction" | (typeof PLAN_NUMBERS)[number]>;

/** The journal page with a calculated plan filled in. A value the journal cannot hold is left out, never rounded. */
export function journalLinkOf(plan: { side: string; quantity: string }, form: { entry_price: string; stop_price: string; contract_multiplier: string }): string {
  const query = new URLSearchParams({ direction: plan.side });
  const values = { quantity: multiplyDecimals(plan.quantity, form.contract_multiplier.trim()) ?? "", entry_price: form.entry_price.trim(), stop_price: form.stop_price.trim() };
  for (const name of PLAN_NUMBERS) if (positive(values[name])) query.set(name, values[name]);
  return `/trade-journal?${query}`;
}

/** The plan in a page address, or null. An address is typed text: what is not a plain number is dropped. */
export function plannedTradeOf(query: Record<string, string | string[] | undefined>): PlannedTrade | null {
  if (query.direction !== "LONG" && query.direction !== "SHORT") return null;
  const read = (name: string) => { const value = query[name]; return typeof value === "string" && positive(value) ? value : ""; };
  return { direction: query.direction, quantity: read("quantity"), entry_price: read("entry_price"), stop_price: read("stop_price") };
}

/** The request for a filled form, or every field that still needs attention. */
export function buildTrade(form: JournalForm, today: string): { payload: Record<string, unknown> } | { problems: Partial<Record<JournalField, string>> } {
  const text = Object.fromEntries(Object.entries(form).map(([key, value]) => [key, value.trim()])) as JournalForm;
  const problems: Partial<Record<JournalField, string>> = {};
  const example = "Use a number above zero with a point for decimals, such as 12.5.";
  if (!text.instrument_name) problems.instrument_name = "Enter what you traded.";
  if (!CURRENCY.test(text.currency)) problems.currency = "Enter three letters, such as USD.";
  if (!["LONG", "SHORT"].includes(text.direction)) problems.direction = "Choose one.";
  if (!positive(text.quantity)) problems.quantity = example;
  if (!DAY.test(text.entry_date)) problems.entry_date = "Enter the date.";
  else if (text.entry_date > today) problems.entry_date = "This date is in the future.";
  if (!positive(text.entry_price)) problems.entry_price = example;
  if (text.stop_price) {
    if (!positive(text.stop_price)) problems.stop_price = example;
    else if (!problems.entry_price && !problems.direction) {
      const side = compareDecimals(text.stop_price, text.entry_price);
      if (text.direction === "LONG" && side >= 0) problems.stop_price = "When you buy first, the stop is below the entry price.";
      if (text.direction === "SHORT" && side <= 0) problems.stop_price = "When you sell first, the stop is above the entry price.";
    }
  }
  if (!text.reason) problems.reason = "Write one sentence. This is what you learn from later.";
  const closed = text.state === "CLOSED";
  if (closed) {
    if (!DAY.test(text.exit_date)) problems.exit_date = "Enter the date.";
    else if (text.exit_date > today) problems.exit_date = "This date is in the future.";
    else if (DAY.test(text.entry_date) && text.exit_date < text.entry_date) problems.exit_date = "This is before the entry date.";
    if (!NUMBER.test(text.exit_price)) problems.exit_price = "Use a number with a point for decimals, such as 12.5.";
    if (!NUMBER.test(text.fees)) problems.fees = "Enter all fees of this trade. Type 0 if there were none.";
  }
  if (Object.keys(problems).length) return { problems };
  return {
    payload: {
      instrument_name: text.instrument_name, currency: text.currency, direction: text.direction, quantity: text.quantity, entry_date: text.entry_date,
      entry_price: text.entry_price, stop_price: text.stop_price || null, setup: text.setup || null, reason: text.reason,
      ...(closed ? {
        exit_date: text.exit_date, exit_price: text.exit_price, fees: text.fees,
        followed_plan: text.followed_plan === "YES" ? true : text.followed_plan === "NO" ? false : null, lesson: text.lesson || null,
      } : {}),
    },
  };
}

const REFUSALS: Record<string, string> = {
  trade_changed_since_it_was_read: "This trade was changed in another window. Reload the page to see the current version, then make your change again.",
  trade_was_removed: "This trade was removed from the journal, so it cannot be changed.",
  trade_not_found: "This trade is not in the journal.",
  trade_date_must_not_be_in_the_future: "A date is in the future. Dates are compared with the current day in UTC.",
  journal_is_full: "The journal has reached its limit of 5,000 trades.",
  idempotency_key_reused_with_different_content: "This form was already saved once with other values. Reload the page and check the trade before saving again.",
};

/** A server refusal in words; an unknown one keeps its own words, so that it is never hidden. */
export function journalRefusal(detail: unknown): string {
  if (typeof detail !== "string") return Array.isArray(detail) ? "Some fields are not valid." : "The request was refused.";
  return REFUSALS[detail] ?? detail.replaceAll("_", " ");
}

const PLAN_WORDS: Record<string, string> = { stop_price: "stop", setup: "setup", reason: "reason" };
/** What a trade record cannot prove about itself: said next to the trade, never hidden. */
export function hindsightNotes(trade: ListedTrade): string[] {
  const notes = [];
  if (trade.entered_after_the_end) notes.push("Entered after it had ended");
  if (trade.changed_plan_fields.length) notes.push(`Changed later: ${trade.changed_plan_fields.map((field) => PLAN_WORDS[field] ?? field).join(", ")}`);
  return notes;
}
export const PLAN_ANSWERS: Record<string, string> = { FOLLOWED: "Followed the plan", NOT_FOLLOWED: "Did not follow it" };

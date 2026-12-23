import { compareDecimals, count, CURRENCY, DAY, dec, isObj, NUMBER, positive, trimmed, type Checked } from "./trade-journal";

/**
 * The idea log of the page: what the backend answers, checked before it is shown, and the form that records an idea or
 * its outcome. The server stays the authority for every rule; the form only names a field that is empty or cannot be
 * right before a request is sent.
 */
export const IDEA_LOG_VERSION = "personal-idea-log-v1";
export const IDEA_PAGE_SIZE = 50;

export type IdeaRevision = {
  idea_id: string; revision: number; status: "OPEN" | "CLOSED" | "VOIDED"; instrument_name: string; currency: string; direction: "UP" | "DOWN";
  start_date: string; start_price: string; expires_on: string; thesis: string; evidence: string; risks: string; invalidation: string;
  benchmark_name: string | null; benchmark_start: string | null; end_date: string | null; end_price: string | null;
  end_reason: "EXPIRED" | "INVALIDATED" | "STOPPED_EARLY" | null; benchmark_end: string | null; acted: boolean | null; lesson: string | null;
  void_reason: string | null; recorded_at: string; move: string | null; against_benchmark: string | null;
};
export type ListedIdea = IdeaRevision & { overdue: boolean; changed_plan_fields: string[]; entered_after_the_end: boolean; days_written_late: number };
export type IdeaGroup = {
  name: string | null; ideas: number; right: number; wrong: number; share_right: string; average_move: string; average_against_benchmark: string | null; with_benchmark: number;
};
export type IdeaStatistics = IdeaGroup & {
  share_right_low: string; share_right_high: string; average_right: string | null; average_wrong: string | null; better_than_benchmark: number;
  first_end: string; last_end: string; changed_later: number; written_late: number; by_acted: IdeaGroup[]; by_end: IdeaGroup[];
};
export type IdeaLog = { total: number; open: number; overdue: number; offset: number; limit: number; ideas: ListedIdea[]; statistics: IdeaStatistics | null };

const TEXTS = ["instrument_name", "thesis", "evidence", "risks", "invalidation", "recorded_at"] as const;

function badRevision(row: unknown): string | null {
  if (!isObj(row) || typeof row.idea_id !== "string" || !Number.isInteger(row.revision)) return "IDEA_IDENTITY_INVALID";
  if (!["OPEN", "CLOSED", "VOIDED"].includes(String(row.status)) || !["UP", "DOWN"].includes(String(row.direction))) return "IDEA_STATE_INVALID";
  if (TEXTS.some((k) => typeof row[k] !== "string" || !row[k]) || !CURRENCY.test(String(row.currency)) || !DAY.test(String(row.start_date)) || !DAY.test(String(row.expires_on))) return "IDEA_TEXT_INVALID";
  if (!dec(row.start_price) || ["benchmark_start", "end_price", "benchmark_end", "move", "against_benchmark"].some((k) => !dec(row[k], true))) return "IDEA_NUMBER_INVALID";
  // A result exists exactly when the idea has an outcome, and one against the benchmark only with both of its values.
  if ((row.move === null) !== (row.end_date === null) || (row.end_price === null) !== (row.end_date === null)) return "IDEA_RESULT_WITHOUT_OUTCOME";
  if ((row.against_benchmark === null) !== (row.end_date === null || row.benchmark_start === null || row.benchmark_end === null)) return "IDEA_BENCHMARK_INVALID";
  if ((row.status === "OPEN" && row.end_date !== null) || (row.status === "CLOSED" && row.end_date === null)) return "IDEA_STATE_INVALID";
  return null;
}

const badGroup = (group: unknown) => !isObj(group) || !(group.name === null || typeof group.name === "string") || ![group.ideas, group.right, group.wrong, group.with_benchmark].every(count)
  || Number(group.ideas) < 1 || Number(group.right) + Number(group.wrong) > Number(group.ideas) || !dec(group.share_right) || !dec(group.average_move)
  || !dec(group.average_against_benchmark, true) || (group.average_against_benchmark === null) !== (group.with_benchmark === 0);

export function validateIdeaLog(body: unknown): Checked<IdeaLog> {
  if (!isObj(body) || body.version !== IDEA_LOG_VERSION || body.evidence_classification !== "USER_PROVIDED_UNVERIFIED") return { ok: false, reason: "IDEA_LOG_VERSION_UNSUPPORTED" };
  if (![body.total, body.open, body.overdue, body.offset, body.limit].every(count) || !Array.isArray(body.ideas) || Number(body.overdue) > Number(body.open)) return { ok: false, reason: "IDEA_LOG_BODY_INVALID" };
  for (const row of body.ideas as unknown[]) {
    const problem = badRevision(row);
    if (problem) return { ok: false, reason: problem };
    if (!isObj(row) || !Array.isArray(row.changed_plan_fields) || typeof row.entered_after_the_end !== "boolean" || !count(row.days_written_late)
      || typeof row.overdue !== "boolean" || (row.overdue && row.status !== "OPEN") || row.status === "VOIDED") return { ok: false, reason: "IDEA_STATE_INVALID" };
  }
  const block = body.statistics;
  if (block !== null) {
    if (badGroup(block) || !isObj(block) || !dec(block.share_right_low) || !dec(block.share_right_high) || !dec(block.average_right, true) || !dec(block.average_wrong, true)
      || ![block.better_than_benchmark, block.changed_later, block.written_late].every(count) || !DAY.test(String(block.first_end)) || !DAY.test(String(block.last_end))) return { ok: false, reason: "STATISTICS_INVALID" };
    for (const groups of [block.by_acted, block.by_end]) {
      if (!Array.isArray(groups) || groups.some(badGroup)) return { ok: false, reason: "STATISTICS_GROUP_INVALID" };
      if (groups.reduce((sum: number, group: IdeaGroup) => sum + group.ideas, 0) !== block.ideas) return { ok: false, reason: "STATISTICS_DO_NOT_ADD_UP" };
    }
  }
  if ((isObj(block) ? Number(block.ideas) : 0) + Number(body.open) !== body.total) return { ok: false, reason: "STATISTICS_DO_NOT_COVER_THE_LOG" };
  return { ok: true, value: body as unknown as IdeaLog };
}

export function validateIdeaHistory(body: unknown): Checked<IdeaRevision[]> {
  if (!isObj(body) || body.version !== IDEA_LOG_VERSION || !Array.isArray(body.revisions) || body.revisions.length === 0) return { ok: false, reason: "HISTORY_BODY_INVALID" };
  for (const [index, row] of (body.revisions as unknown[]).entries()) {
    const problem = badRevision(row);
    if (problem) return { ok: false, reason: problem };
    if ((row as IdeaRevision).revision !== index + 1) return { ok: false, reason: "HISTORY_HAS_A_GAP" };
  }
  return { ok: true, value: body.revisions as IdeaRevision[] };
}

const FIELDS = ["instrument_name", "direction", "currency", "start_date", "start_price", "expires_on", "thesis", "evidence", "risks", "invalidation", "benchmark_name", "benchmark_start",
  "state", "end_reason", "end_date", "end_price", "benchmark_end", "acted", "lesson"] as const;
export type IdeaField = (typeof FIELDS)[number];
export type IdeaForm = Record<IdeaField, string>;
export const IDEA_FIELDS: readonly IdeaField[] = FIELDS;
export const EMPTY_IDEA_FORM = { ...Object.fromEntries(FIELDS.map((field) => [field, ""])), state: "OPEN" } as IdeaForm;

/** A saved idea as the form shows it; the numbers lose only zeros after the decimal point. */
export function ideaFormOf(row: IdeaRevision): IdeaForm {
  return {
    instrument_name: row.instrument_name, direction: row.direction, currency: row.currency, start_date: row.start_date, start_price: trimmed(row.start_price), expires_on: row.expires_on,
    thesis: row.thesis, evidence: row.evidence, risks: row.risks, invalidation: row.invalidation, benchmark_name: row.benchmark_name ?? "", benchmark_start: trimmed(row.benchmark_start),
    state: row.end_date ? "CLOSED" : "OPEN", end_reason: row.end_reason ?? "", end_date: row.end_date ?? "", end_price: trimmed(row.end_price), benchmark_end: trimmed(row.benchmark_end),
    acted: row.acted === null ? "" : row.acted ? "YES" : "NO", lesson: row.lesson ?? "",
  };
}

/** The request for a filled form, or every field that still needs attention. */
export function buildIdea(form: IdeaForm, today: string): { payload: Record<string, unknown> } | { problems: Partial<Record<IdeaField, string>> } {
  const text = Object.fromEntries(Object.entries(form).map(([key, value]) => [key, value.trim()])) as IdeaForm;
  const problems: Partial<Record<IdeaField, string>> = {};
  const example = "Use a number above zero with a point for decimals, such as 12.5."; const zero = "Use a number with a point for decimals, such as 12.5.";
  if (!text.instrument_name) problems.instrument_name = "Enter what the idea is about.";
  if (!text.direction) problems.direction = "Choose one.";
  if (!CURRENCY.test(text.currency)) problems.currency = "Enter three letters, such as USD.";
  if (!DAY.test(text.start_date)) problems.start_date = "Enter the date.";
  else if (text.start_date > today) problems.start_date = "This date is in the future.";
  if (!positive(text.start_price)) problems.start_price = example;
  if (!DAY.test(text.expires_on)) problems.expires_on = "Enter the date. An idea without an end can never be wrong.";
  else if (!problems.start_date && text.expires_on <= text.start_date) problems.expires_on = "This must be after the start.";
  if (!text.thesis) problems.thesis = "Write what you expect and why.";
  if (!text.evidence) problems.evidence = "Name at least one source.";
  if (!text.risks) problems.risks = "Write the strongest argument against your idea.";
  if (!text.invalidation) problems.invalidation = "Write what would make you give the idea up.";
  if (text.benchmark_start && !positive(text.benchmark_start)) problems.benchmark_start = example;
  else if (text.benchmark_name && !text.benchmark_start) problems.benchmark_start = "Enter its value on the start date.";
  if (text.benchmark_start && !text.benchmark_name) problems.benchmark_name = "Name what this value belongs to.";
  const ended = text.state === "CLOSED";
  if (ended) {
    if (!text.end_reason) problems.end_reason = "Choose one.";
    else if (text.end_reason === "EXPIRED" && text.expires_on > today) problems.end_reason = "The last day has not come yet.";
    if (!DAY.test(text.end_date)) problems.end_date = "Enter the date.";
    else if (text.end_date > today) problems.end_date = "This date is in the future.";
    else if (text.start_date && text.end_date < text.start_date) problems.end_date = "This is before the start.";
    else if (text.expires_on && text.end_date > text.expires_on) problems.end_date = "Use the last price on or before the day the idea ends.";
    if (!NUMBER.test(text.end_price)) problems.end_price = zero;
    if (text.benchmark_end && !NUMBER.test(text.benchmark_end)) problems.benchmark_end = zero;
    else if (text.benchmark_end && !text.benchmark_start) problems.benchmark_start = "Enter its value on the start date.";
  }
  if (Object.keys(problems).length) return { problems };
  return {
    payload: {
      instrument_name: text.instrument_name, currency: text.currency, direction: text.direction, start_date: text.start_date, start_price: text.start_price, expires_on: text.expires_on,
      thesis: text.thesis, evidence: text.evidence, risks: text.risks, invalidation: text.invalidation, benchmark_name: text.benchmark_name || null, benchmark_start: text.benchmark_start || null,
      ...(ended ? {
        end_date: text.end_date, end_price: text.end_price, end_reason: text.end_reason, benchmark_end: text.benchmark_end || null,
        acted: text.acted === "YES" ? true : text.acted === "NO" ? false : null, lesson: text.lesson || null,
      } : {}),
    },
  };
}

const REFUSALS: Record<string, string> = {
  idea_changed_since_it_was_read: "This idea was changed in another window. Reload the page to see the current version, then make your change again.",
  idea_was_removed: "This idea was removed, so it cannot be changed.",
  idea_date_must_not_be_in_the_future: "A date is in the future. Dates are compared with the current day in UTC.",
  idea_has_not_expired_yet: "The last day of this idea has not come yet. Days are counted in UTC.",
  idea_log_is_full: "The list has reached its limit of 5,000 ideas.",
  idempotency_key_reused_with_different_content: "This form was already saved once with other values. Reload the page and check the idea before saving again.",
};

/** A server refusal in words; an unknown one keeps its own words, so that it is never hidden. */
export function ideaRefusal(detail: unknown): string {
  if (typeof detail !== "string") return Array.isArray(detail) ? "Some fields are not valid." : "The request was refused.";
  return REFUSALS[detail] ?? detail.replaceAll("_", " ");
}

export const IDEA_WORDS: Record<string, string> = {
  instrument_name: "name", currency: "currency", direction: "direction", start_date: "start date", start_price: "start price", expires_on: "end date", thesis: "expectation", evidence: "evidence",
  risks: "counterargument", invalidation: "what would prove it wrong", benchmark_name: "comparison", benchmark_start: "comparison start", end_date: "outcome date", end_price: "outcome price",
  end_reason: "reason it ended", benchmark_end: "comparison end", acted: "whether you acted", lesson: "lesson",
};
export const END_REASONS = [["EXPIRED", "Its time was up"], ["INVALIDATED", "It was proved wrong"], ["STOPPED_EARLY", "I ended it early"]] as const;
export const endReason = (name: string | null) => END_REASONS.find(([id]) => id === name)?.[1] ?? "Not said";
export const ACTED: Record<string, string> = { ACTED: "Traded on it", NOT_ACTED: "Did not trade on it" };

/** What a record cannot prove about itself: said next to the idea, never hidden. */
export function ideaNotes(idea: ListedIdea): string[] {
  const notes = [];
  if (idea.entered_after_the_end) notes.push("Written down after it had ended");
  else if (idea.days_written_late) notes.push(`Written down ${idea.days_written_late} days after its start`);
  if (idea.changed_plan_fields.length) notes.push(`Changed later: ${idea.changed_plan_fields.map((field) => IDEA_WORDS[field] ?? field).join(", ")}`);
  return notes;
}

/** What one version changed against the one before it, in the words of the form. */
export function ideaChange(row: IdeaRevision, before: IdeaRevision | undefined): string {
  if (!before) return row.end_date ? "Written down with its outcome" : "Written down";
  if (row.status === "VOIDED") return `Removed: ${row.void_reason}`;
  const ended = row.end_date !== null && before.end_date === null; const reopened = row.end_date === null && before.end_date !== null;
  const outcome = ["end_date", "end_price", "end_reason", "benchmark_end", "acted", "lesson"];
  const changed = Object.keys(IDEA_WORDS).filter((field) => row[field as keyof IdeaRevision] !== before[field as keyof IdeaRevision] && !((ended || reopened) && outcome.includes(field))).map((field) => IDEA_WORDS[field]);
  return [ended ? "Outcome added" : reopened ? "Opened again" : null, changed.length ? `Changed ${changed.join(", ")}` : null].filter(Boolean).join(". ") || "Saved without a change";
}

/** Right when the price went the expected way at all; null without an outcome. */
export const wasRight = (row: IdeaRevision) => (row.move === null ? null : row.move.startsWith("-") ? "WRONG" : compareDecimals(row.move, "0") === 0 ? "UNCHANGED" : "RIGHT");

import { dec, isObj, units } from "./rebalance";
import type { Journal } from "./trade-journal";

/** The trades since a saved test against what the test leads to expect. The server calculates; this file checks the answer. */
export type StrategyWatch = {
  setup: string; saved_on: string; expected: { trades: number; average_percent: string; check_part_alone: boolean };
  watch: number; limit_percent: string; false_alarms_percent: string;
  trades: { trade_id: string; closed_on: string; instrument: string; result_percent: string; behind_percent: string }[];
  alarm_after: number | null; as_far_behind_percent: string | null; noticed_percent: string | null; noticed_after: number | null;
  left_out: { before_the_test: number; open: number; after_the_watch: number }; notes: string[]; limitations: string[];
};

const share = (v: unknown): v is string => dec(v) && units(v) >= 0n && units(v) <= 100n * 10n ** 8n;
const count = (v: unknown): v is number => typeof v === "number" && Number.isInteger(v) && v >= 0;
const texts = (v: unknown): v is string[] => Array.isArray(v) && v.every((item) => typeof item === "string");

/** Refuses an answer that contradicts itself: an alarm must be the first trade beyond the limit, and no other. */
export function validateStrategyWatch(body: unknown): { ok: true; value: StrategyWatch } | { ok: false; reason: string } {
  if (!isObj(body) || body.version !== "strategy-watch-v1" || body.authority !== "RESEARCH_ONLY") return { ok: false, reason: "WATCH_VERSION_UNSUPPORTED" };
  const { expected, trades, left_out: left } = body;
  if (!isObj(expected) || !Array.isArray(trades) || !isObj(left) || typeof body.setup !== "string" || typeof body.saved_on !== "string") return { ok: false, reason: "WATCH_BODY_INVALID" };
  if (!count(expected.trades) || !dec(expected.average_percent) || typeof expected.check_part_alone !== "boolean" || !count(body.watch) || !dec(body.limit_percent)
    || !share(body.false_alarms_percent) || ![left.before_the_test, left.open, left.after_the_watch].every(count) || !texts(body.notes)) return { ok: false, reason: "WATCH_FIELD_INVALID" };
  if ((body.noticed_percent !== null && !share(body.noticed_percent)) || (body.noticed_after !== null && !count(body.noticed_after))) return { ok: false, reason: "WATCH_FIELD_INVALID" };
  if (!trades.every((row) => isObj(row) && [row.trade_id, row.closed_on, row.instrument].every((v) => typeof v === "string") && dec(row.result_percent) && dec(row.behind_percent))) return { ok: false, reason: "WATCH_TRADE_INVALID" };
  const limit = units(String(body.limit_percent));
  const first = trades.findIndex((row) => units(String((row as Record<string, unknown>).behind_percent)) > limit);
  if (limit < 0n || trades.length > body.watch || body.alarm_after !== (first < 0 ? null : first + 1)
    || (trades.length ? !share(body.as_far_behind_percent) : body.as_far_behind_percent !== null)) return { ok: false, reason: "WATCH_CONTRADICTS_ITSELF" };
  if (!texts(body.limitations) || !body.limitations.length) return { ok: false, reason: "WATCH_LIMITATIONS_MISSING" };
  return { ok: true, value: body as unknown as StrategyWatch };
}

/** The setups with at least one closed trade, in every currency, by name. */
export const closedSetups = (journal: Pick<Journal, "statistics">): string[] =>
  [...new Set(journal.statistics.flatMap((block) => block.by_setup.flatMap((group) => (group.name ? [group.name] : []))))].sort((a, b) => a.localeCompare(b));

export type WatchWord = { tone: "neutral" | "negative" | "warning"; title: string; text: string };

/** What the answer means, in one sentence. */
export function watchWords(watch: StrategyWatch): WatchWord {
  const { alarm_after: alarm, trades } = watch; const done = trades.length;
  if (alarm !== null) return { tone: "negative", title: "Stop and check this strategy",
    text: `After trade ${alarm} your results were further behind the test than bad luck usually explains. This stays so, even if later trades are better.` };
  if (units(watch.expected.average_percent) <= 0n) return { tone: "warning", title: "The test itself earned nothing",
    text: "An average trade did not earn money in the test. Results like that are no reason to go on." };
  if (!done) return { tone: "neutral", title: "No trades to compare yet", text: `Write down trades with the setup "${watch.setup}". Only closed trades entered after the day of this test count.` };
  if (done >= watch.watch) return { tone: "neutral", title: "The watch is over without an alarm", text: "Test the strategy again on newer prices before you go on." };
  return { tone: "neutral", title: "Nothing unusual so far", text: `Your results are within what luck explains after ${done} of ${watch.watch} trades. That is no proof that the strategy works.` };
}

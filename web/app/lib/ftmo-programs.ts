import { NO_RULE, type RulesForm } from "./evaluation-rules";

/**
 * The programs of FTMO as its own page stated them on the day below. The owner chose this firm on 2026-12-24.
 * They only fill the form in: the reader sees every answer, can change it, and the server checks all of them. The page
 * names percentages of the starting capital; the form needs money, so the size of the account is asked first.
 */
export const FTMO_SOURCE = { document_url: "https://ftmo.com/en/trading-objectives/", read_on: "2026-12-24" } as const;

type Program = { id: string; name: string; target: number | null; daily: number; total: number; kind: "STATIC" | "TRAILING_END_OF_DAY" | "TRAILING_INTRADAY"; days: number | null; bestDay: number | null; note: string };
const SWING = "Bought from 17 December 2026 in selected countries. FTMO names the countries only at checkout. Elsewhere the Swing account has the rules of the 2-Step Standard.";
export const FTMO_PROGRAMS: readonly Program[] = [
  { id: "2-step-challenge", name: "2-Step, first phase", target: 10, daily: 5, total: 10, kind: "STATIC", days: 4, bestDay: null, note: "The second phase follows." },
  { id: "2-step-verification", name: "2-Step, second phase", target: 5, daily: 5, total: 10, kind: "STATIC", days: 4, bestDay: null, note: "" },
  { id: "2-step-swing-challenge", name: "2-Step Swing with 3 % a day, first phase", target: 10, daily: 3, total: 10, kind: "STATIC", days: 4, bestDay: null, note: SWING },
  { id: "2-step-swing-verification", name: "2-Step Swing with 3 % a day, second phase", target: 6, daily: 3, total: 10, kind: "STATIC", days: 4, bestDay: null, note: SWING },
  { id: "1-step", name: "1-Step", target: 10, daily: 3, total: 10, kind: "TRAILING_END_OF_DAY", days: null, bestDay: 50, note: "For orders from 12 October 2026." },
  { id: "instant", name: "Instant", target: null, daily: 3, total: 10, kind: "TRAILING_INTRADAY", days: null, bestDay: 30, note: "It has no target. A payout needs the best day to be at most 30 % of the profit, and that is not checked here." },
];

/** ``percent`` of a typed amount in cents, exactly; ``null`` if the amount is not whole money or the share is no whole cent. */
function share(size: string, percent: number): string | null {
  const read = /^0*(\d{1,12})(?:\.(\d{1,2}))?$/.exec(size.trim());
  if (!read) return null;
  const cents = BigInt(read[1] + (read[2] ?? "").padEnd(2, "0")) * BigInt(percent);
  if (cents <= BigInt(0) || cents % BigInt(100) !== BigInt(0)) return null;
  const text = (cents / BigInt(100)).toString().padStart(3, "0");
  return text.endsWith("00") ? text.slice(0, -2) : `${text.slice(0, -2)}.${text.slice(-2)}`;
}

/** The form with the program's rules; test, days, size and currency stay the reader's. ``null`` when the size cannot be read. */
export function withFtmo(form: RulesForm, id: string): RulesForm | null {
  const program = FTMO_PROGRAMS.find((item) => item.id === id);
  if (!program) return null;
  const daily = share(form.initial_balance, program.daily); const total = share(form.initial_balance, program.total);
  const target = program.target === null ? "" : share(form.initial_balance, program.target);
  if (daily === null || total === null || target === null) return null;
  const trailing = program.kind !== "STATIC";
  return {
    ...form, source: "FIRM_PUBLISHED_DOCUMENT", firm: "FTMO", program: `${program.name}, ${form.initial_balance.trim()}`, document_url: FTMO_SOURCE.document_url,
    document_version: `As read on ${FTMO_SOURCE.read_on}`, retrieved_on: FTMO_SOURCE.read_on, time_zone: "Europe/Prague", daily_reset_local_time: "00:00", touching: "NO",
    has_daily_loss: "YES", daily_loss_amount: daily, daily_loss_reference: "START_OF_DAY_BALANCE", daily_loss_open: "YES",
    has_drawdown: "YES", drawdown_amount: total, drawdown_kind: program.kind, drawdown_open: "YES", peak_open: trailing ? "NO" : "", drawdown_lock: trailing ? "NO" : "",
    has_target: program.target === null ? "NO" : "YES", target_amount: target, target_open: program.target === null ? "" : "NO",
    has_minimum_days: program.days === null ? "NO" : "YES", minimum_trading_days: program.days === null ? "" : String(program.days),
    has_best_day: program.bestDay === null ? "NO" : "YES", best_day_share_percent: program.bestDay === null ? "" : String(program.bestDay),
    // The page names no leverage for one market, and an evaluation is open to every market, on news and on weekends.
    has_leverage: "", maximum_leverage: "", has_markets: "NO", allowed_instruments: "", news: NO_RULE, weekend: NO_RULE,
  };
}

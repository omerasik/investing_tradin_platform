import { dec, isObj, units } from "./rebalance";

/** A portfolio on recorded closing prices, day by day. The server calculates; this file checks the answer and words it. */
export type PerformanceProblem = { code: string; symbol: string | null; day: string | null; ratio: string | null };
export type Performance = {
  source: { provider: string; invented: boolean; fetched_at: string; first: string; last: string };
  problem: PerformanceProblem | null; days: { day: string; value: string | null; growth: string | null }[];
  start: string | null; from_first_entry: boolean; end: string | null;
  period_return: string | null; annual_return: string | null; deepest_fall: string | null;
  funds: { symbol: string; period_return: string | null }[];
  entries_after_the_end: number; dividends_entered: string; dividends_listed: string;
  /** What was held on the last recorded day, at its close. Empty while a split is open, because the quantity would be wrong. */
  holdings: { symbol: string; quantity: string; cost: string; close: string | null; value: string | null; gain: string | null }[];
};
/** What drives the ups and downs: today's holdings on their recorded past. A row without a symbol is cash. */
export type PortfolioRisk = {
  problem: { code: string; symbol: string | null } | null; first: string | null; last: string | null; sessions: number; sessions_needed: number; left_out: number;
  volatility: string | null; rows: { symbol: string | null; weight: string; volatility: string; part: string }[];
  closest: { symbols: [string, string]; correlation: string } | null; worst_day: string | null; worst_return: string | null;
};
export type PortfolioPerformance = { portfolio_id: string; currency: string; unavailable_reason: string | null; performance: Performance | null; risk: PortfolioRisk | null };

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const ONE = 10n ** 8n;
const orNull = (check: (v: unknown) => boolean) => (v: unknown) => v === null || check(v);
const day = (v: unknown): v is string => typeof v === "string" && DAY.test(v);
const text = (v: unknown): v is string => typeof v === "string" && v !== "";
const between = (from: string, to: string) => (Date.parse(to) - Date.parse(from)) / 86_400_000;

/** Refuses an answer that contradicts itself: a return without its days, a rate a year before a year is over. */
export function validatePerformance(body: unknown, portfolioId: string): { ok: true; value: PortfolioPerformance } | { ok: false; reason: string } {
  const no = (reason: string) => ({ ok: false as const, reason });
  if (!isObj(body) || body.schema_version !== "personal-portfolio-performance-v1") return no("PERFORMANCE_VERSION_UNSUPPORTED");
  if (body.portfolio_id !== portfolioId || !text(body.currency)) return no("PERFORMANCE_OF_ANOTHER_PORTFOLIO");
  const p = body.performance;
  if (p === null) return text(body.unavailable_reason) && body.risk === null ? { ok: true, value: body as unknown as PortfolioPerformance } : no("PERFORMANCE_WITHOUT_A_REASON");
  if (!isObj(p) || body.unavailable_reason !== null || !isObj(p.source) || !Array.isArray(p.days) || !Array.isArray(p.funds) || !Array.isArray(p.holdings)) return no("PERFORMANCE_BODY_INVALID");
  const { source, problem } = p;
  if (!text(source.provider) || typeof source.invented !== "boolean" || !text(source.fetched_at) || !day(source.first) || !day(source.last)) return no("PERFORMANCE_SOURCE_INVALID");
  if (problem !== null && (!isObj(problem) || !text(problem.code) || !orNull(text)(problem.symbol) || !orNull(day)(problem.day) || !orNull(dec)(problem.ratio))) return no("PERFORMANCE_PROBLEM_INVALID");
  const days = p.days as Performance["days"];
  if (!days.every((row, i) => isObj(row) && day(row.day) && (i === 0 || days[i - 1].day < row.day) && orNull(dec)(row.value) && orNull(dec)(row.growth) && (row.growth === null || row.value !== null))) return no("PERFORMANCE_DAY_INVALID");
  if (!(p.holdings as Performance["holdings"]).every((row) => isObj(row) && text(row.symbol) && dec(row.quantity) && dec(row.cost)
    && (row.close === null ? row.value === null && row.gain === null : dec(row.close) && dec(row.value) && dec(row.gain) && units(row.value!) - units(row.cost) === units(row.gain!)))) return no("PERFORMANCE_HOLDING_INVALID");
  if (!p.funds.every((row) => isObj(row) && text(row.symbol) && orNull(dec)(row.period_return)) || !dec(p.dividends_entered) || !dec(p.dividends_listed)
    || !Number.isInteger(p.entries_after_the_end) || Number(p.entries_after_the_end) < 0 || typeof p.from_first_entry !== "boolean"
    || ![p.start, p.end].every(orNull(day)) || ![p.period_return, p.annual_return, p.deepest_fall].every(orNull(dec))) return no("PERFORMANCE_FIELD_INVALID");
  if ((p.period_return === null) !== (problem !== null) || (p.period_return === null) !== (p.deepest_fall === null) || (p.period_return === null && (p.annual_return !== null || p.funds.length > 0))) return no("PERFORMANCE_CONTRADICTS_ITSELF");
  if (p.period_return !== null) {
    const last = days.filter((row) => row.growth !== null).at(-1);
    if (!last || last.day !== p.end || p.start === null || units(last.growth!) - ONE !== units(String(p.period_return))
      || (p.annual_return !== null) !== (between(String(p.start), String(p.end)) >= 365)) return no("PERFORMANCE_CONTRADICTS_ITSELF");
  }
  const bad = riskProblem(body.risk);
  return bad ? no(bad) : { ok: true, value: body as unknown as PortfolioPerformance };
}

/** Parts that do not add up to the whole within rounding, or figures next to a problem, are refused. */
function riskProblem(risk: unknown): string | null {
  if (!isObj(risk) || !Array.isArray(risk.rows)) return "RISK_BODY_INVALID";
  const { problem, closest } = risk;
  if (![risk.sessions, risk.sessions_needed, risk.left_out].every((v) => Number.isInteger(v) && Number(v) >= 0) || ![risk.first, risk.last, risk.worst_day].every(orNull(day))
    || ![risk.volatility, risk.worst_return].every(orNull(dec)) || (problem !== null && (!isObj(problem) || !text(problem.code) || !orNull(text)(problem.symbol)))) return "RISK_FIELD_INVALID";
  if (closest !== null && (!isObj(closest) || !Array.isArray(closest.symbols) || closest.symbols.length !== 2 || !closest.symbols.every(text) || !dec(closest.correlation)
    || units(closest.correlation) > ONE || units(closest.correlation) < -ONE)) return "RISK_FIELD_INVALID";
  const rows = risk.rows as PortfolioRisk["rows"];
  if (!rows.every((row) => isObj(row) && orNull(text)(row.symbol) && dec(row.weight) && dec(row.volatility) && dec(row.part))) return "RISK_ROW_INVALID";
  const figures = [risk.volatility, risk.worst_return, risk.worst_day, risk.first, risk.last];
  if (problem !== null) return figures.slice(0, 3).some((v) => v !== null) || rows.length || closest !== null ? "RISK_CONTRADICTS_ITSELF" : null;
  const off = (field: "weight" | "part") => { const gap = rows.reduce((sum, row) => sum + units(row[field]), 0n) - ONE; return (gap < 0n ? -gap : gap) > BigInt(rows.length); };
  return figures.some((v) => v === null) || !rows.length || off("weight") || off("part") || Number(risk.sessions) < Number(risk.sessions_needed) ? "RISK_CONTRADICTS_ITSELF" : null;
}

/** Why the ups and downs cannot be split, in words. A split problem is told next to the return already. */
export function riskWords(risk: PortfolioRisk): string {
  const name = risk.problem?.symbol ?? "a holding";
  switch (risk.problem?.code) {
    case "NOTHING_HELD": return "You held nothing on the last recorded day.";
    case "NO_SESSIONS": return "No trading day is recorded yet.";
    case "NO_PRICE": return `There is no usable price record of ${name} up to the last recorded day. Without every holding the parts would be wrong.`;
    case "TOO_FEW_SESSIONS": return `Only ${risk.sessions} trading days can be used, because the record of ${name} is short or has gaps. It takes ${risk.sessions_needed}.`;
    case "NO_MOVEMENT": return "The recorded prices of your holdings did not move.";
    case "NO_VALUE": return "Your holdings had no value on the last recorded day.";
    case "SPLIT_NOT_ENTERED": case "SPLIT_UNKNOWN_TO_THE_SOURCE": case "SPLIT_ENTERED_DIFFERENTLY": return `First settle the split of ${name} named under "How it went".`;
    default: return `${(risk.problem?.code ?? "not available").replaceAll("_", " ").toLowerCase()}.`;
  }
}

/** Why there is nothing to show, and what to do about it. */
export function unavailableWords(reason: string): { title: string; text: string } {
  if (reason === "SHARE_PRICES_NOT_CONNECTED") return { title: "No closing prices are connected", text: "This needs the closing price of every day. A price you type in covers one day only. Connect recorded share prices to see it." };
  if (reason === "SHARE_PRICES_NOT_READABLE") return { title: "The recorded prices cannot be read", text: "They are missing, were changed, or their licence has ended. Record them again." };
  return { title: "Not available", text: `${reason.replaceAll("_", " ").toLowerCase()}.` };
}

/** What stops the calculation, in words. ``say`` writes a day. */
export function problemWords(problem: PerformanceProblem, say: (day: string) => string): string {
  const name = problem.symbol ?? "a holding", when = problem.day ? ` on ${say(problem.day)}` : "";
  const ratio = problem.ratio ? units(problem.ratio) : 0n;
  const times = problem.ratio ? problem.ratio.replace(/\.?0+$/, "") : "";
  const split = ratio >= ONE ? `${times} new shares for each old one` : `each share became ${times}`;
  switch (problem.code) {
    case "NO_ENTRIES": return "Record a deposit first.";
    case "NO_SESSIONS": return "No trading day is recorded yet.";
    case "ENTRIES_AFTER_THE_LAST_SESSION": return "Your entries are newer than the last recorded price. Record newer prices.";
    case "NO_PRICE": return `There is no recorded price of ${name}${when}, nor a full set of prices on any later day.`;
    case "NO_PRICE_WHEN_MONEY_MOVED": return `There is no recorded price of ${name}${when}, and you moved money on that day. What the money did and what the prices did cannot be told apart.`;
    case "NO_TIME_HAS_PASSED": return "Needs recorded prices of at least two trading days.";
    case "VALUE_WITHOUT_MONEY": return `The portfolio had a value${when} without any money in it. Check your entries.`;
    case "SPLIT_NOT_ENTERED": return `${name} was split${when} (${split}). Record this split, otherwise the value would be wrong.`;
    case "SPLIT_UNKNOWN_TO_THE_SOURCE": return `You recorded a split of ${name}${when} that the price source does not list for that day. Check its date.`;
    case "SPLIT_ENTERED_DIFFERENTLY": return `The split of ${name}${when} has another ratio in the price source (${split}). Check your entry.`;
    default: return `${problem.code.replaceAll("_", " ").toLowerCase()}.`;
  }
}

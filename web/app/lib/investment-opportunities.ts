/** Companies worth a closer look. The server compares and orders; this file checks the answer and puts it into words. */
import { formatCompactAmount, formatPercent, formatRatio, formatShare } from "./format-decimal";
import { dec, isObj } from "./rebalance";

export const QUESTION_KEYS = ["price", "profit", "growth", "debt", "cash", "trend", "swings"] as const;
export type QuestionKey = (typeof QUESTION_KEYS)[number];
export type Verdict = "FOR" | "AGAINST" | "SAME" | "UNKNOWN";
export type Question = { key: QuestionKey; higher_is_better: boolean; middle: string | null; companies: number };
export type Figure = { key: QuestionKey; value: string | null; verdict: Verdict; reason: string | null; day: string | null };
export type Opportunity = {
  instrument_id: string; symbol: string; status: "RANKED" | "TOO_LITTLE_KNOWN" | "EXPIRED"; place: number | null;
  speaks_for: number; speaks_against: number; unknown: number; figures: Figure[]; period_end: string; expires_on: string;
  currency: string | null; close: string | null; close_day: string | null; deepest_fall: string | null;
};
export type Opportunities = {
  state: "AVAILABLE" | "UNAVAILABLE"; reason: string | null; as_of: string; price_provider: string | null; prices_invented: boolean | null;
  questions: Question[]; companies: Opportunity[]; without_report: string[];
};

/** What is asked, how the answer reads on either side, and what would turn it. */
export const WORDS: Record<QuestionKey, { name: string; asks: string; good: string; bad: string; rises: string; falls: string }> = {
  price: { name: "Price / earnings", asks: "Is the share cheap for its profit?", good: "cheaper for its profit than the middle company", bad: "dearer for its profit than the middle company", rises: "Price / earnings rises above", falls: "Price / earnings falls below" },
  profit: { name: "Return on equity", asks: "Does the company earn much on its owners' money?", good: "earns more on its owners' money", bad: "earns less on its owners' money", rises: "Return on equity rises above", falls: "Return on equity falls below" },
  growth: { name: "Revenue growth", asks: "Do its sales grow fast?", good: "sales grow faster", bad: "sales grow more slowly", rises: "Revenue growth rises above", falls: "Revenue growth falls below" },
  debt: { name: "Long-term debt / equity", asks: "Does it owe little?", good: "owes less for its size", bad: "owes more for its size", rises: "Long-term debt / equity rises above", falls: "Long-term debt / equity falls below" },
  cash: { name: "Free cash flow", asks: "Is cash left over after investing?", good: "cash is left over", bad: "more cash goes out than comes in", rises: "Free cash flow rises above", falls: "Free cash flow falls below" },
  trend: { name: "Price over one year", asks: "Did the share rise more than the others?", good: "rose more, or fell less", bad: "rose less, or fell more", rises: "The change over one year rises above", falls: "The change over one year falls below" },
  swings: { name: "Swings in a year", asks: "Is its price calm?", good: "a calmer price", bad: "a wilder price", rises: "The swings rise above", falls: "The swings fall below" },
};

const DAY = /^\d{4}-\d{2}-\d{2}$/;
const text = (v: unknown): v is string => typeof v === "string" && v !== "";
const day = (v: unknown) => text(v) && DAY.test(v);
const decOrNull = (v: unknown) => v === null || dec(v);

function figureIsRight(figure: Figure, question: Question): boolean {
  if (!isObj(figure) || figure.key !== question.key || !decOrNull(figure.value) || (figure.day !== null && !day(figure.day))) return false;
  if (figure.verdict === "UNKNOWN") return text(figure.reason);
  if (figure.value === null) return figure.verdict === "AGAINST" && text(figure.reason);
  if (question.middle === null || figure.reason !== null) return false;
  const above = Number(figure.value) - Number(question.middle);
  if (above === 0) return true; // closer together than this number type can tell apart
  return figure.verdict === (above > 0 === question.higher_is_better ? "FOR" : "AGAINST");
}

/** Refuses an answer that contradicts itself: a figure on the wrong side of the middle, counts that do not add up, places out of order. */
export function validateOpportunities(body: unknown): { ok: true; value: Opportunities } | { ok: false; reason: string } {
  const no = (reason: string) => ({ ok: false as const, reason });
  if (!isObj(body) || body.version !== "investment-opportunities-v1") return no("OPPORTUNITIES_VERSION_UNSUPPORTED");
  const view = body as unknown as Opportunities;
  if (!Array.isArray(view.companies) || !Array.isArray(view.questions) || !Array.isArray(view.without_report) || !view.without_report.every(text) || !text(view.as_of)) return no("OPPORTUNITIES_BODY_INVALID");
  if (view.state === "UNAVAILABLE") return text(view.reason) && view.companies.length === 0 ? { ok: true, value: view } : no("OPPORTUNITIES_WITHOUT_A_REASON");
  if (view.state !== "AVAILABLE" || view.companies.length === 0) return no("OPPORTUNITIES_BODY_INVALID");
  const { questions } = view;
  if (questions.length !== QUESTION_KEYS.length || !questions.every((q, i) => isObj(q) && q.key === QUESTION_KEYS[i] && typeof q.higher_is_better === "boolean" && decOrNull(q.middle) && Number.isInteger(q.companies))) return no("QUESTION_INVALID");
  let last: Opportunity | null = null;
  for (const card of view.companies) {
    if (!isObj(card) || !text(card.instrument_id) || !text(card.symbol) || !day(card.period_end) || !day(card.expires_on) || !decOrNull(card.close) || !decOrNull(card.deepest_fall)
      || (card.close !== null && (!text(card.currency) || !day(card.close_day)))) return no("COMPANY_INVALID");
    if (!Array.isArray(card.figures) || card.figures.length !== questions.length || !card.figures.every((figure, i) => figureIsRight(figure, questions[i]))) return no("FIGURE_INVALID");
    const count = (verdict: Verdict) => card.figures.filter((figure) => figure.verdict === verdict).length;
    if (card.speaks_for !== count("FOR") || card.speaks_against !== count("AGAINST") || card.unknown !== count("UNKNOWN")) return no("COUNT_INVALID");
    if ((card.status === "RANKED") !== Number.isInteger(card.place)) return no("PLACE_INVALID");
    if (card.status === "RANKED") {
      if (last && (last.status !== "RANKED" || last.speaks_for - last.speaks_against < card.speaks_for - card.speaks_against || (last.place ?? 0) > (card.place ?? 0))) return no("PLACE_INVALID");
    } else if (card.status !== "EXPIRED" && card.status !== "TOO_LITTLE_KNOWN") return no("COMPANY_INVALID");
    last = card;
  }
  if (new Set(view.companies.map((card) => card.instrument_id)).size !== view.companies.length) return no("COMPANY_TWICE");
  return { ok: true, value: view };
}

export function figureText(key: QuestionKey, value: string): string {
  if (key === "price" || key === "debt") return formatRatio(value) ?? value;
  if (key === "cash") return Number(value) === 0 ? "zero" : formatCompactAmount(value) ?? value;
  return (key === "growth" || key === "trend" ? formatPercent(value, 1) : formatShare(value, 1)) ?? value;
}

/** What would turn each answer that speaks for a company: the figure crossing what it was compared with. */
export function turningPoints(card: Opportunity, questions: readonly Question[]): string[] {
  return card.figures.flatMap((figure, i) => {
    const { middle, higher_is_better: higher } = questions[i];
    if (figure.verdict !== "FOR" || middle === null) return [];
    return [`${higher ? WORDS[figure.key].falls : WORDS[figure.key].rises} ${figureText(figure.key, middle)}`];
  });
}

export function unknownText(reason: string | null): string {
  switch (reason) {
    case "MADE_A_LOSS": return "made a loss, so there is no price for its profit";
    case "EQUITY_BELOW_ZERO": return "owes more than it owns";
    case "TOO_FEW_COMPANIES_TO_COMPARE": return "too few companies have this figure";
    case "PRICE_TOO_OLD": return "the newest price is more than a week old";
    case "LESS_THAN_A_YEAR_OF_PRICES": return "less than a year of prices is recorded";
    case "NO_RECORDED_PRICE_OF_THIS_SHARE": case "NO_PRICE_KNOWN_AT_THIS_DATE": return "no price is recorded";
    case "NON_POSITIVE_DENOMINATOR": case "ZERO_DENOMINATOR": return "cannot be calculated from its figures";
    default: return "not in its report, or not clear there";
  }
}

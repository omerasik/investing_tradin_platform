/**
 * Puts the English text of a page into another language. The English text in the source is the key; the dictionary holds
 * sentences with numbered gaps, such as "Valid until {0}." -> "Son geçerlilik günü: {0}.". What fills a gap is translated too.
 * A text without an entry stays English, so nothing is ever hidden. English itself never comes here.
 */
import { TURKISH as turkish } from "./tr/index";

export type Locale = "en" | "tr";
export const LOCALES: readonly Locale[] = ["en", "tr"];

/** A child that is not text (an element) stands in a sentence as one of these characters. */
export const HOLE = 0xe000;
const HOLES = "\\ue000-\\uf8ff";
const LETTERS = /[A-Za-z]{2}/;
const GAP = /\{(\d+)\}/g;
const DROPPED = /\{\d+=\}/g;
const MONTHS: Record<string, string> = {
  Jan: "Oca", Feb: "Şub", Mar: "Mar", Apr: "Nis", May: "May", Jun: "Haz", Jul: "Tem", Aug: "Ağu", Sep: "Eyl", Sept: "Eyl", Oct: "Eki", Nov: "Kas", Dec: "Ara",
};
const DATE = /\b(\d{1,2} )?(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec) (\d{4})\b/g;

/** What fills a gap: anything, but not across the end of a sentence, so that joined sentences are found one by one. */
const GAP_VALUE = "((?:(?![.!?]\\s)[\\s\\S])*?)";
/**
 * Sentences with gaps are tried only on texts up to this length. A gap matches any run of characters, so the time to try one
 * grows quickly with the length of the text; at this length the slowest sentence takes about 10 ms, at 2,000 it took 260 ms.
 * The longest sentence with gaps has 274 characters. A longer text is still tried sentence by sentence.
 */
export const PATTERN_LIMIT = 600;

type Pattern = { test: RegExp; order: number[]; to: string; weight: number };
const escape = (text: string) => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/** ``name`` is a word every match must contain; patterns are kept by it, so that only a few are tried for a text. */
function compile(entries: Record<string, string>) {
  const exact = new Map<string, string>();
  const byWord = new Map<string, Pattern[]>();
  for (const [from, to] of Object.entries(entries)) {
    if (!/\{\d+\}/.test(from)) { exact.set(from, to); continue; }
    const literal = from.replace(GAP, "\u0000");
    // A word next to a gap may continue inside it ("candle{0}"), so only whole words between other characters count.
    const words = literal.match(/(?<![A-Za-z\u0000])[A-Za-z]+(?![A-Za-z\u0000])/g) ?? [];
    const word = words.sort((a, b) => b.length - a.length)[0] ?? "";
    const order: number[] = [];
    const source = from.split(GAP).map((part, i) => (i % 2 === 1 ? (order.push(Number(part)), GAP_VALUE) : escape(part))).join("");
    const pattern = { test: new RegExp(`^${source}$`), order, to, weight: literal.replace(/\u0000/g, "").length };
    byWord.set(word, [...(byWord.get(word) ?? []), pattern]);
  }
  return { exact, byWord };
}

const compiled = compile(turkish);
const kept = new Map<string, string | null>();
const KEPT_AT_MOST = 4_000;

function find(text: string, depth: number): string | null {
  const whole = compiled.exact.get(text);
  if (whole !== undefined) return whole;
  if (depth > 4 || text.length > PATTERN_LIMIT) return null;
  const tried: Pattern[] = [...(compiled.byWord.get("") ?? [])];
  for (const word of new Set(text.match(/[A-Za-z]+/g) ?? [])) tried.push(...(compiled.byWord.get(word) ?? []));
  tried.sort((a, b) => b.weight - a.weight);
  for (const { test, order, to } of tried) {
    const match = test.exec(text);
    if (!match) continue;
    const filled = new Map(order.map((gap, i) => [gap, match[i + 1]]));
    // "{1=}" leaves a gap out on purpose, such as the English plural "s".
    return to.replace(DROPPED, "").replace(GAP, (_, gap: string) => translateTurkish(filled.get(Number(gap)) ?? "", depth + 1));
  }
  return null;
}

/** A text made of several sentences that are known one by one, as code often joins them. */
function bySentence(text: string, depth: number): string | null {
  const sentences = text.split(/(?<=[.!?])\s+(?=\S)/);
  if (sentences.length < 2) return null;
  const turkish = sentences.map((sentence) => translateTurkish(sentence, depth + 1));
  return turkish.some((sentence, i) => sentence !== sentences[i]) ? turkish.join(" ") : null;
}

/** The Turkish of a text, with the same space around it; the text itself where nothing is known. */
export function translateTurkish(text: string, depth = 0): string {
  if (!LETTERS.test(text)) return text;
  const known = kept.get(text);
  if (known !== undefined) return known ?? text;
  const [, before, core, after] = /^(\s*)([\s\S]*?)(\s*)$/.exec(text) as RegExpExecArray;
  const flat = core.replace(/\s+/g, " ");
  const found = find(flat, depth) ?? bySentence(flat, depth) ?? core;
  const dated = found.replace(DATE, (_, day: string | undefined, month: string, year: string) => `${day ?? ""}${MONTHS[month]} ${year}`);
  const result = before + dated + after;
  if (kept.size >= KEPT_AT_MOST) kept.clear();
  kept.set(text, result === text ? null : result);
  return result;
}

export const hasLetters = (text: string): boolean => LETTERS.test(text);
export const HOLE_PATTERN = new RegExp(`([${HOLES}])`);

export function parseLocale(chosen: string | undefined | null, accepted: string | null | undefined): Locale {
  if (chosen === "en" || chosen === "tr") return chosen;
  return /^\s*tr\b/i.test(accepted ?? "") ? "tr" : "en";
}

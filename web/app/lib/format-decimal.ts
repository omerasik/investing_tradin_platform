/**
 * Presentation-only formatting of canonical decimal strings.
 *
 * The canonical string is authoritative and is never replaced: every formatter takes it as input, works with
 * exact integer arithmetic (BigInt, no floating point) and returns display text only. A value that is not a
 * plain decimal is returned as null so the caller shows UNAVAILABLE -- a missing or malformed number is never
 * rendered as zero.
 */

const DECIMAL = /^([+-]?)(\d+)(?:\.(\d+))?$/;
const MINUS = "\u2212";
const MAX_DIGITS = 80;

export type Sign = "positive" | "negative" | "zero";

interface Parsed { negative: boolean; digits: bigint; scale: number }

function parse(text: string | null | undefined): Parsed | null {
  if (typeof text !== "string") return null;
  const match = DECIMAL.exec(text.trim());
  if (!match) return null;
  const [, sign, whole, fraction = ""] = match;
  if (whole.length + fraction.length > MAX_DIGITS) return null;
  const digits = BigInt(whole + fraction);
  return { negative: sign === "-" && digits !== 0n, digits, scale: fraction.length };
}

/** Round |digits|/10^scale to `places` decimals, half to even (exact; no float). */
function roundScaled(digits: bigint, scale: number, places: number): bigint {
  if (scale <= places) return digits * 10n ** BigInt(places - scale);
  const divisor = 10n ** BigInt(scale - places);
  const quotient = digits / divisor;
  const remainder = digits % divisor;
  const twice = remainder * 2n;
  if (twice > divisor || (twice === divisor && quotient % 2n === 1n)) return quotient + 1n;
  return quotient;
}

function group(whole: string): string {
  return whole.replace(/\B(?=(\d{3})+(?!\d))/g, ",");
}

function render(scaled: bigint, places: number, trim: number): string {
  const text = scaled.toString().padStart(places + 1, "0");
  const whole = places === 0 ? text : text.slice(0, text.length - places);
  let fraction = places === 0 ? "" : text.slice(text.length - places);
  while (fraction.length > trim && fraction.endsWith("0")) fraction = fraction.slice(0, -1);
  return fraction ? `${group(whole)}.${fraction}` : group(whole);
}

export function signOf(text: string | null | undefined): Sign | null {
  const parsed = parse(text);
  if (!parsed) return null;
  return parsed.digits === 0n ? "zero" : parsed.negative ? "negative" : "positive";
}

/**
 * A fraction as a signed percentage: "0.012345" -> "+1.23%". A non-zero value that rounds to zero is shown as
 * "<0.01%" with its sign rather than as a misleading "0.00%".
 */
export function formatPercent(fraction: string | null | undefined, places = 2): string | null {
  const parsed = parse(fraction);
  if (!parsed) return null;
  // x * 100: shift the scale by two (exact).
  const scale = Math.max(0, parsed.scale - 2);
  const shiftedDigits = parsed.scale >= 2 ? parsed.digits : parsed.digits * 10n ** BigInt(2 - parsed.scale);
  const scaled = roundScaled(shiftedDigits, scale, places);
  if (parsed.digits === 0n) return `${render(0n, places, places)}%`;
  const sign = parsed.negative ? MINUS : "+";
  if (scaled === 0n) return `${sign}<${render(1n, places, places)}%`;
  return `${sign}${render(scaled, places, places)}%`;
}

/**
 * The change from ``previous`` to ``current`` as a fraction of ``previous``, exact to ten decimals
 * (half to even): "100" -> "101.5" is "0.0150000000". Null when either value is missing or the
 * starting value is not positive, because no percentage change is defined there.
 */
export function changeFraction(previous: string | null | undefined, current: string | null | undefined): string | null {
  const from = parse(previous);
  const to = parse(current);
  if (!from || !to || from.negative || from.digits === 0n) return null;
  const scale = Math.max(from.scale, to.scale);
  const start = from.digits * 10n ** BigInt(scale - from.scale);
  const end = (to.negative ? -to.digits : to.digits) * 10n ** BigInt(scale - to.scale);
  const difference = end - start;
  const magnitude = (difference < 0n ? -difference : difference) * 10n ** 10n;
  const quotient = magnitude / start;
  const twice = (magnitude % start) * 2n;
  const rounded = twice > start || (twice === start && quotient % 2n === 1n) ? quotient + 1n : quotient;
  const text = rounded.toString().padStart(11, "0");
  return `${difference < 0n && rounded !== 0n ? "-" : ""}${text.slice(0, -10)}.${text.slice(-10)}`;
}

/** ``left - right`` as exact decimal text, padding zeros removed. Null when either value is missing or malformed. */
export function subtractDecimal(left: string | null | undefined, right: string | null | undefined): string | null {
  const a = parse(left);
  const b = parse(right);
  if (!a || !b) return null;
  const scale = Math.max(a.scale, b.scale);
  const aligned = (value: Parsed) => (value.negative ? -1n : 1n) * value.digits * 10n ** BigInt(scale - value.scale);
  const difference = aligned(a) - aligned(b);
  const text = (difference < 0n ? -difference : difference).toString().padStart(scale + 1, "0");
  const whole = scale === 0 ? text : `${text.slice(0, -scale)}.${text.slice(-scale)}`;
  return trimDecimal(`${difference < 0n ? "-" : ""}${whole}`);
}

/** A dimensionless ratio (Sharpe, Sortino) to two decimals, signed with a real minus: "1.2345" -> "1.23". */
export function formatRatio(text: string | null | undefined, places = 2): string | null {
  const parsed = parse(text);
  if (!parsed) return null;
  const scaled = roundScaled(parsed.digits, parsed.scale, places);
  return `${parsed.negative && scaled !== 0n ? MINUS : ""}${render(scaled, places, places)}`;
}

/** Price: scale-aware precision, at least two decimals, trailing zeros trimmed down to two. */
export function formatPrice(text: string | null | undefined): string | null {
  const parsed = parse(text);
  if (!parsed) return null;
  const magnitude = parsed.digits === 0n ? 0 : parsed.digits.toString().length - parsed.scale; // digits before the point
  const places = magnitude >= 4 ? 2 : magnitude >= 1 ? 4 : 8;
  const scaled = roundScaled(parsed.digits, parsed.scale, places);
  const sign = parsed.negative && scaled !== 0n ? MINUS : "";
  return `${sign}${render(scaled, places, 2)}`;
}

/** Strategy equity is a growth multiple of the starting balance (1 = start): "1.0234" -> "1.0234x". */
export function formatEquityMultiple(text: string | null | undefined): string | null {
  const parsed = parse(text);
  if (!parsed) return null;
  const scaled = roundScaled(parsed.digits, parsed.scale, 4);
  return `${parsed.negative && scaled !== 0n ? MINUS : ""}${render(scaled, 4, 4)}\u00d7`;
}

/** Exposure fraction without noise: "1.00000" -> "1", "-0.5000" -> "\u22120.5". */
export function formatExposure(text: string | null | undefined): string | null {
  const parsed = parse(text);
  if (!parsed) return null;
  const places = Math.min(parsed.scale, 6);
  const scaled = roundScaled(parsed.digits, parsed.scale, places);
  return `${parsed.negative && scaled !== 0n ? MINUS : ""}${render(scaled, places, 0)}`;
}

const TIMESTAMP = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2}):(\d{2})(?:\.\d+)?(Z|[+-]\d{2}:\d{2})$/;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

export interface ReadableTime { text: string; iso: string }

/**
 * A readable, locale-independent UTC rendering: "5 Jan 2026" for a midnight-UTC bar (the caller labels the
 * column or field "UTC"; the tooltip and `dateTime` keep the recorded instant), otherwise
 * "5 Jan 2026, 14:30 UTC" (seconds only when present). The original timestamp is returned unchanged so the
 * caller can keep it in `dateTime`/tooltips. A non-UTC offset is converted, and the original offset stays visible
 * through `iso`.
 */
export function readableTimestamp(value: string | null | undefined): ReadableTime | null {
  if (typeof value !== "string") return null;
  const match = TIMESTAMP.exec(value.trim());
  if (!match) return null;
  const instant = new Date(value);
  if (Number.isNaN(instant.valueOf())) return null;
  const [year, month, day, hour, minute, second] = [
    instant.getUTCFullYear(), instant.getUTCMonth(), instant.getUTCDate(),
    instant.getUTCHours(), instant.getUTCMinutes(), instant.getUTCSeconds(),
  ];
  const date = `${day} ${MONTHS[month]} ${year}`;
  if (hour === 0 && minute === 0 && second === 0) return { text: date, iso: value };
  const clock = `${String(hour).padStart(2, "0")}:${String(minute).padStart(2, "0")}${second ? `:${String(second).padStart(2, "0")}` : ""}`;
  return { text: `${date}, ${clock} UTC`, iso: value };
}

/** A multiple such as a coverage or valuation ratio: "1.2345" -> "1.23×". */
export function formatMultiple(text: string | null | undefined, places = 2): string | null {
  const shown = formatRatio(text, places);
  return shown === null ? null : `${shown}\u00d7`;
}

const SCALES: readonly [number, string][] = [[12, "T"], [9, "B"], [6, "M"], [3, "K"]];

/**
 * A monetary amount in readable form without its currency (the caller shows the currency code beside it):
 * "1234567890" -> "1.23B", "-2500" -> "\u22122.50K", "999" -> "999.00". Exact integer arithmetic with a single
 * half-even rounding; the canonical string stays authoritative in the caller's tooltip/data attribute.
 */
export function formatCompactAmount(text: string | null | undefined): string | null {
  const parsed = parse(text);
  if (!parsed) return null;
  let exponent = 0;
  let suffix = "";
  for (const [candidate, label] of SCALES) {
    // |value| >= 10^candidate  <=>  digits >= 10^(candidate + scale)
    if (parsed.digits >= 10n ** BigInt(candidate + parsed.scale)) { exponent = candidate; suffix = label; break; }
  }
  const scaled = roundScaled(parsed.digits, parsed.scale + exponent, 2);
  return `${parsed.negative && scaled !== 0n ? MINUS : ""}${render(scaled, 2, 2)}${suffix}`;
}

/** An exact decimal without its padding zeros: "0.010000000000" -> "0.01". Nothing is rounded. */
export function trimDecimal(text: string): string {
  return /^-?\d+\.\d+$/.test(text) ? text.replace(/\.?0+$/, "") : text;
}

/** A share of a whole, such as a margin or a weight: "0.4" -> "40.00%". A level, so it carries no plus sign. */
export function formatShare(fraction: string | null | undefined, places = 2): string | null {
  return formatPercent(fraction, places)?.replace(/^\+/, "") ?? null;
}

/** A percentage metric as text. Growth is a change and keeps its sign; a margin or a return is a level. */
export function percentText(metricId: string, value: string | null): string | null {
  return metricId.includes("growth") ? formatPercent(value) : formatShare(value);
}

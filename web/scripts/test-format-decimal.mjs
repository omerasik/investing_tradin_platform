import assert from "node:assert/strict";
import {
  formatEquityMultiple, formatExposure, formatPercent, formatPrice, formatRatio, readableTimestamp, signOf,
} from "../app/lib/format-decimal.ts";

const M = "\u2212";
// percentages: exact shift, half-even rounding, sign always shown, tiny values never shown as 0.00%
assert.equal(formatPercent("0.012345"), "+1.23%");
assert.equal(formatPercent("0.012350"), "+1.24%");   // half-even on a tie: 1.235 -> 1.24 (3 is odd)
assert.equal(formatPercent("0.012250"), "+1.22%");   // 1.225 -> 1.22 (2 is even)
assert.equal(formatPercent("-0.27791974288854859534296379493"), `${M}27.79%`);
assert.equal(formatPercent("0"), "0.00%");
assert.equal(formatPercent("-0.000"), "0.00%");
assert.equal(formatPercent("0.00000001"), "+<0.01%");
assert.equal(formatPercent("-0.00000001"), `${M}<0.01%`);
assert.equal(formatPercent("1"), "+100.00%");
assert.equal(formatPercent("0.5", 0), "+50%");
assert.equal(formatPercent("12.3456789012345678901234567"), "+1,234.57%");
for (const bad of ["", "abc", "1e-3", "NaN", "Infinity", "1,5", "--1", "0.", ".5", null, undefined, "1".repeat(90)])
  assert.equal(formatPercent(bad), null, String(bad));

// prices: precision follows magnitude; at least two decimals; grouping; no float
assert.equal(formatPrice("105"), "105.00");
assert.equal(formatPrice("102.5000000"), "102.50");
assert.equal(formatPrice("102.123456"), "102.1235");
assert.equal(formatPrice("64321.987654"), "64,321.99");
assert.equal(formatPrice("0.000123456789"), "0.00012346");
assert.equal(formatPrice("0"), "0.00");
assert.equal(formatPrice("9999.999"), "10,000.00");
assert.equal(formatPrice(`not-a-number`), null);
assert.equal(formatPrice(undefined), null);

// equity multiples and exposure
assert.equal(formatEquityMultiple("1.02344999"), "1.0234\u00d7");
assert.equal(formatEquityMultiple("1"), "1.0000\u00d7");
assert.equal(formatExposure("1.000000"), "1");
assert.equal(formatExposure("-0.5000"), `${M}0.5`);
assert.equal(formatExposure("0"), "0");
assert.equal(formatEquityMultiple(null), null);

// sign classification (zero is neutral; "-0" is zero)
assert.equal(signOf("0.1"), "positive");
assert.equal(signOf("-0.1"), "negative");
assert.equal(signOf("-0.0"), "zero");
assert.equal(signOf("x"), null);

// exactness: 28-digit values survive the shift (no float round trip)
assert.equal(formatPercent("0.1234567890123456789012345678", 20), "+12.34567890123456789012%");

// timestamps: readable UTC, original preserved, offsets converted, garbage -> null
assert.deepEqual(readableTimestamp("2026-01-05T00:00:00Z"), { text: "5 Jan 2026", iso: "2026-01-05T00:00:00Z" });
assert.deepEqual(readableTimestamp("2026-01-05T14:30:00Z"), { text: "5 Jan 2026, 14:30 UTC", iso: "2026-01-05T14:30:00Z" });
assert.equal(readableTimestamp("2026-01-05T14:30:07.250Z").text, "5 Jan 2026, 14:30:07 UTC");
assert.equal(readableTimestamp("2026-01-05T15:30:00+01:00").text, "5 Jan 2026, 14:30 UTC");
assert.equal(readableTimestamp("2026-01-05T15:30:00+01:00").iso, "2026-01-05T15:30:00+01:00");
for (const bad of ["2026-01-05", "yesterday", "2026-13-45T00:00:00Z", null, undefined, ""]) assert.equal(readableTimestamp(bad), null, String(bad));
// ratios: two decimals, minus sign glyph, near-zero never shown as a signed zero, garbage -> null
assert.equal(formatRatio("1.23456789"), "1.23");
assert.equal(formatRatio("-0.5"), `${M}0.50`);
assert.equal(formatRatio("0"), "0.00");
assert.equal(formatRatio("-0.0021"), `${M}<0.01`);
assert.equal(formatRatio("0.004"), "<0.01");
assert.equal(formatRatio("21.04849396"), "21.05");
assert.equal(formatRatio("NaN"), null);
assert.equal(formatRatio(undefined), null);
console.log("format-decimal: OK");

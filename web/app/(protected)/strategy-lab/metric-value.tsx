import React from "react";
import { Missing } from "../../components/browse";
import { formatPercent, formatRatio, formatShare } from "../../lib/format-decimal";
import { codeWords } from "../../lib/status-language";

/**
 * Names and readable forms of the results a study stores. The stored text is authoritative: it stays in
 * the tooltip and is printed in full in the variant's details. Formatting is exact decimal arithmetic on
 * that text; a value it cannot read is shown as stored.
 */
type Format = "change" | "share" | "ratio" | "count";

const METRICS: Record<string, { label: string; format: Format; unit?: string }> = {
  total_return: { label: "Return", format: "change" },
  sharpe_daily_annualized: { label: "Sharpe", format: "ratio" },
  max_drawdown: { label: "Largest fall", format: "share" },
  trades: { label: "Trades", format: "count" },
  break_even_bps_per_side: { label: "Cost limit", format: "ratio", unit: "bps" },
  positive_month_fraction: { label: "Months with a gain", format: "share" },
  worst_month_return: { label: "Worst month", format: "change" },
  funding_window_crossings: { label: "Funding times held", format: "count" },
  exposure: { label: "Average exposure", format: "share" },
  turnover: { label: "Turnover", format: "ratio" },
  gross_return_sum: { label: "Sum of returns", format: "change" },
  bars_evaluated: { label: "Bars tested", format: "count" },
  near_tie_decisions: { label: "Close calls", format: "count" },
};

/** The results most studies record, offered before anything is read. */
export const RESULT_CHOICES = ["total_return", "sharpe_daily_annualized", "max_drawdown", "trades", "break_even_bps_per_side"] as const;

export function metricLabel(key: string): string {
  return METRICS[key]?.label ?? codeWords(key);
}

export function metricText(key: string, stored: string): string {
  const metric = METRICS[key];
  const text = metric?.format === "change" ? formatPercent(stored)
    : metric?.format === "share" ? formatShare(stored)
      : metric?.format === "ratio" ? formatRatio(stored)
        : metric?.format === "count" && /^\d+$/.test(stored) ? formatRatio(stored, 0)
          : null;
  return text ? `${text}${metric?.unit ? ` ${metric.unit}` : ""}` : stored;
}

/** A stored result in readable form. A missing one is named, never zero. */
export function MetricValue({ name, value }: { name: string; value: string | null | undefined }) {
  if (value === null || value === undefined) return <Missing>Not available</Missing>;
  return <span className="num whitespace-nowrap" title={`Stored value: ${value}`}>{metricText(name, value)}</span>;
}

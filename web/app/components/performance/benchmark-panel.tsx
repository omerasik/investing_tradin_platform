import React from "react";
import { KeyValueGrid } from "../key-value-grid";
import { ExactValue } from "../trade-explorer/exact-value";
import { METRIC_LABELS, reasonText, type BenchmarkSection } from "../../lib/performance-analytics";

const ORDER = ["tracking_error", "information_ratio", "beta", "correlation", "alpha_annualized", "mean_active_return_annualized", "up_capture", "down_capture"];

export function BenchmarkPanel({ benchmark }: { benchmark: BenchmarkSection }) {
  const metrics = benchmark.metrics ?? {};
  return (
    <div data-testid="benchmark-metrics">
      <KeyValueGrid columns={4} items={ORDER.filter((name) => name in metrics).map((name) => {
        const meta = METRIC_LABELS[name] ?? { label: name, kind: "ratio" as const };
        const metric = metrics[name];
        return {
          key: name, label: meta.label,
          value: metric.value === null ? <span className="xv-missing" title={metric.reason ?? undefined}>{reasonText(metric.reason)}</span>
            : <ExactValue exact={metric.value} kind={meta.kind} label={meta.label} signed={name === "alpha_annualized" || name === "mean_active_return_annualized"} />,
        };
      })} />
      <p className="m-0 text-2xs text-fg-subtle">
        {benchmark.observations} aligned periods, {benchmark.periods_per_year} periods per year (declared). Relative metrics use a zero risk-free rate by definition.
      </p>
    </div>
  );
}

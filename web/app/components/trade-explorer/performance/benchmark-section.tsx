"use client";

import React, { useMemo, useState } from "react";
import type { UTCTimestamp } from "lightweight-charts";
import { Facts, Missing } from "../../browse";
import { DataTable } from "../../data-table";
import { StateNotice } from "../../ui/panel";
import { formatRatio } from "../../../lib/format-decimal";
import {
  BENCHMARK_RELATIVE, BENCHMARK_TOTALS, plotNumber, reasonText, type BenchmarkPoint, type BenchmarkSection,
} from "../../../lib/performance-analytics";
import { codeWords } from "../../../lib/status-language";
import { themeColor } from "../../../lib/theme-colors";
import { CHART_CANVAS, ChartFrame, LegendItem, useThemedChart, type ChartSetup } from "../chart-frame";
import { ExactValue } from "../exact-value";
import { Timestamp } from "../timestamp";

const palette = () => ({ strategy: themeColor("--accent", "#3b82f6"), benchmark: themeColor("--fg-muted", "#94a3b8") });

/** Growth of 1 for the strategy and the verified benchmark; every figure is the server's text, drawn without arithmetic. */
function EquityVersusBenchmarkChart({ points, label }: { points: BenchmarkPoint[]; label: string }) {
  const [selected, setSelected] = useState(points.length - 1);
  const index = Math.min(selected, points.length - 1);
  const shown = points[index];
  const setup = useMemo<ChartSetup>(() => (chart, { LineSeries }) => {
    const drawable = points.map((point) => ({
      time: (Date.parse(point.time) / 1000) as UTCTimestamp, strategy: plotNumber(point.strategy) as number, benchmark: plotNumber(point.benchmark) as number,
    }));
    const colors = palette();
    const priceFormat = { type: "price", precision: 4, minMove: 0.0001 } as const;
    const strategy = chart.addSeries(LineSeries, { color: colors.strategy, lineWidth: 2, priceFormat });
    const benchmark = chart.addSeries(LineSeries, { color: colors.benchmark, lineWidth: 2, lineStyle: 2, priceFormat, priceLineVisible: false });
    strategy.setData(drawable.map((p) => ({ time: p.time, value: p.strategy })));
    benchmark.setData(drawable.map((p) => ({ time: p.time, value: p.benchmark })));
    chart.subscribeCrosshairMove((param) => {
      if (param.time === undefined) return;
      const at = drawable.findIndex((p) => p.time === param.time);
      if (at >= 0) setSelected(at);
    });
    return () => {
      const next = palette();
      strategy.applyOptions({ color: next.strategy });
      benchmark.applyOptions({ color: next.benchmark });
    };
  }, [points]);
  const { container, ready } = useThemedChart(setup);

  return (
    <ChartFrame testId="benchmark-chart"
      legend={<>
        <span>Bar <strong className="font-medium text-fg">{shown.bar_index}</strong>, <Timestamp value={shown.time} /></span>
        <LegendItem label="Strategy" line="accent" value={formatRatio(shown.strategy, 4)} exact={shown.strategy} />
        <LegendItem label="Benchmark" line="dashed" value={formatRatio(shown.benchmark, 4)} exact={shown.benchmark} />
      </>}
      slider={{ id: "benchmark-bar-slider", label: "Inspect bar", count: points.length, value: index, onChange: setSelected,
        valueText: `Bar ${shown.bar_index}: strategy ${shown.strategy}, benchmark ${shown.benchmark}` }}
      notes={<span>Both lines start at 1 on the first bar. Only bars with the same time are compared, and no value is filled in.</span>}>
      <div ref={container} className={CHART_CANVAS} role="img" aria-busy={!ready}
        aria-label={`Growth of 1 at the first bar: strategy (solid) against ${label} (dashed), ${points.length} bars.`} />
    </ChartFrame>
  );
}

/** Benchmark-relative section: the verified association, the aligned chart and the server's relative statistics. */
export function BenchmarkSectionView({ benchmark }: { benchmark: BenchmarkSection }) {
  if (benchmark.state !== "AVAILABLE" || !benchmark.metrics || !benchmark.chart || !benchmark.association || !benchmark.verification) {
    const association = benchmark.association;
    return (
      <StateNotice title={association ? "The benchmark could not be verified" : "No benchmark"} role="note">
        <span data-testid="benchmark-reason" title={benchmark.reason ?? undefined}>
          {reasonText(benchmark.reason)}.{" "}
          {association ? `The declared benchmark is ${association.benchmark_label} (${association.benchmark_instrument_id}). Nothing is compared, and no gap is filled by assumption.`
            : "Alpha, beta, tracking error and capture ratios need a declared benchmark that passed its check."}
        </span>
      </StateNotice>
    );
  }
  const { association, verification, metrics, relative } = benchmark;
  return (
    <div className="flex min-w-0 flex-col gap-4" data-testid="benchmark-available">
      <p className="ui m-0 max-w-[80ch] text-sm text-fg-muted" data-testid="benchmark-identity"
        title={[association.return_convention, association.valuation_frequency, verification.adjustment_status].join(", ")}>
        <strong className="font-medium text-fg">{association.benchmark_label}</strong> ({association.benchmark_instrument_id}, {association.currency}),{" "}
        {verification.aligned_periods} periods matched by exact timestamp. Returns: {codeWords(association.return_convention).toLowerCase()}. Prices: {codeWords(String(verification.adjustment_status)).toLowerCase()}.
        The operator declared this benchmark and it was checked against the sealed data.
      </p>
      <div data-testid="benchmark-totals">
        <Facts items={BENCHMARK_TOTALS.map((item) => ({ label: item.label, value: (
          <span data-testid={`benchmark-metric-${item.name}`}><ExactValue exact={metrics[item.name]?.value ?? null} kind="percent" label={item.label.toLowerCase()} signed /></span>
        ) }))} />
      </div>
      <EquityVersusBenchmarkChart points={benchmark.chart.points} label={association.benchmark_label} />
      {relative?.state === "AVAILABLE" ? (
        <div>
          <DataTable caption="Strategy against the benchmark" captionHidden ariaLabel="Strategy against the benchmark" testId="benchmark-relative-table" className="mb-0">
            <thead><tr><th scope="col">Figure</th><th scope="col" className="r">Value</th><th scope="col">Note</th></tr></thead>
            <tbody>
              {BENCHMARK_RELATIVE.map((item) => {
                const entry = metrics[item.name];
                const value = entry?.value ?? null;
                return (
                  <tr key={item.name} data-testid={`benchmark-metric-${item.name}`}>
                    <th scope="row">{item.label}</th>
                    <td className="r num">
                      {value === null ? <Missing>Unavailable</Missing> : item.kind === "ratio" ? <span title={`Exact: ${value}`}>{formatRatio(value)}</span>
                        : <ExactValue exact={value} kind={item.name === "tracking_error" ? "share" : "percent"} label={item.label.toLowerCase()} signed={item.name !== "tracking_error"} />}
                    </td>
                    <td className="text-fg-muted">{entry?.reason ? <span title={entry.reason}>{reasonText(entry.reason)}</span> : null}</td>
                  </tr>
                );
              })}
            </tbody>
          </DataTable>
          <p className="ui m-0 mt-2 text-xs text-fg-muted">Uses the {relative.periods_per_year} periods per year you chose and a risk-free rate of zero.</p>
        </div>
      ) : (
        <StateNotice title="No comparison per year yet" role="note">
          <span data-testid="benchmark-relative-reason" title={relative?.reason}>{reasonText(relative?.reason)}</span>
        </StateNotice>
      )}
    </div>
  );
}

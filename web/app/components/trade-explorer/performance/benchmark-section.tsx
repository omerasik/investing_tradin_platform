"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, UTCTimestamp } from "lightweight-charts";
import { Metric, StateNotice } from "../../ui/panel";
import { formatRatio } from "../../../lib/format-decimal";
import {
  BENCHMARK_RELATIVE, BENCHMARK_TOTALS, plotNumber, reasonText, type BenchmarkPoint, type BenchmarkSection,
} from "../../../lib/performance-analytics";
import { ExactValue } from "../exact-value";

function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

/** Growth of 1 for the strategy and the verified benchmark; every figure is the server's text, drawn without arithmetic. */
function EquityVersusBenchmarkChart({ points, label }: { points: BenchmarkPoint[]; label: string }) {
  const container = useRef<HTMLDivElement>(null);
  const [selected, setSelected] = useState(points.length - 1);
  const [ready, setReady] = useState(false);
  const drawable = useMemo(() => points.map((point) => ({
    time: Date.parse(point.time) / 1000, strategy: plotNumber(point.strategy), benchmark: plotNumber(point.benchmark),
  })), [points]);
  const shown = points[Math.min(selected, points.length - 1)];

  useEffect(() => {
    const element = container.current;
    if (!element) return;
    let disposed = false;
    let cleanup: (() => void) | undefined;
    import("lightweight-charts").then(({ LineSeries, createChart }) => {
      if (disposed) return;
      const colors = () => ({
        strategy: token("--accent", "#3b82f6"), benchmark: token("--fg-muted", "#94a3b8"), text: token("--fg-subtle", "#8394a8"),
        grid: token("--line-subtle", "#1c2733"), border: token("--line", "#263342"),
      });
      const c = colors();
      const chart: IChartApi = createChart(element, {
        autoSize: true,
        layout: { background: { color: "transparent" }, textColor: c.text, fontFamily: token("--font-sans", "sans-serif"), fontSize: 11, attributionLogo: false },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        timeScale: { borderColor: c.border, rightOffset: 2 }, rightPriceScale: { borderColor: c.border },
      });
      const strategy = chart.addSeries(LineSeries, { color: c.strategy, lineWidth: 2, title: "Strategy", priceFormat: { type: "price", precision: 4, minMove: 0.0001 } });
      const benchmark = chart.addSeries(LineSeries, { color: c.benchmark, lineWidth: 2, lineStyle: 2, title: "Benchmark", priceFormat: { type: "price", precision: 4, minMove: 0.0001 } });
      strategy.setData(drawable.map((p) => ({ time: p.time as UTCTimestamp, value: p.strategy as number })));
      benchmark.setData(drawable.map((p) => ({ time: p.time as UTCTimestamp, value: p.benchmark as number })));
      chart.timeScale().fitContent();
      chart.subscribeCrosshairMove((param) => {
        if (param.time === undefined) return;
        const at = drawable.findIndex((p) => p.time === (param.time as number));
        if (at >= 0) setSelected(at);
      });
      const retheme = () => {
        const n = colors();
        chart.applyOptions({ layout: { textColor: n.text }, grid: { vertLines: { color: n.grid }, horzLines: { color: n.grid } },
          timeScale: { borderColor: n.border }, rightPriceScale: { borderColor: n.border } });
        strategy.applyOptions({ color: n.strategy });
        benchmark.applyOptions({ color: n.benchmark });
      };
      window.addEventListener("tip:theme", retheme);
      setReady(true);
      cleanup = () => { window.removeEventListener("tip:theme", retheme); chart.remove(); };
    });
    return () => { disposed = true; cleanup?.(); };
  }, [drawable]);

  return (
    <figure className="rolling-chart ui m-0 flex min-w-0 flex-col rounded-md border border-line-subtle bg-surface-inset" data-testid="benchmark-chart">
      <div className="num flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-line-subtle px-3 py-2 text-xs text-fg-muted" data-testid="benchmark-legend" aria-live="polite">
        <span>bar <strong className="text-fg">{shown.bar_index}</strong> · {shown.time}</span>
        <span>Strategy <strong className="text-fg" title={`Exact: ${shown.strategy}`}>{formatRatio(shown.strategy, 4)}</strong></span>
        <span>Benchmark <strong className="text-fg" title={`Exact: ${shown.benchmark}`}>{formatRatio(shown.benchmark, 4)}</strong></span>
      </div>
      <div ref={container} className="relative h-[clamp(240px,40vh,380px)] w-full overflow-visible" role="img" aria-busy={!ready}
        aria-label={`Growth of 1 at the first bar: strategy (solid) versus ${label} (dashed), ${points.length} bars.`} />
      <div className="flex flex-wrap items-center gap-3 border-t border-line-subtle px-3 py-2 text-2xs text-fg-subtle">
        <label htmlFor="benchmark-bar-slider" className="font-medium text-fg-muted">Inspect bar</label>
        <input id="benchmark-bar-slider" type="range" min={0} max={points.length - 1} step={1} value={Math.min(selected, points.length - 1)}
          onChange={(event) => setSelected(Number(event.target.value))} className="min-w-40 flex-1"
          aria-valuetext={`Bar ${shown.bar_index}: strategy ${shown.strategy}, benchmark ${shown.benchmark}`} />
      </div>
      <figcaption className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line-subtle px-3 py-1.5 text-2xs text-fg-subtle">
        <span>Both series start at 1 on the first bar and are compounded from exactly aligned returns; no value is filled or interpolated.</span>
        <span>
          TradingView Lightweight Charts™ Copyright (c) 2025 TradingView, Inc.{" "}
          <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">https://www.tradingview.com/</a>
        </span>
      </figcaption>
    </figure>
  );
}

/** Benchmark-relative section: the verified association, the aligned chart and the server's relative statistics. */
export function BenchmarkSectionView({ benchmark }: { benchmark: BenchmarkSection }) {
  if (benchmark.state !== "AVAILABLE" || !benchmark.metrics || !benchmark.chart || !benchmark.association || !benchmark.verification) {
    const association = benchmark.association;
    return (
      <StateNotice tone="neutral" title={association ? "Benchmark could not be verified" : "Not available"} role="note" className="pa-unavailable">
        <span data-testid="benchmark-reason">
          {reasonText(benchmark.reason)}.{" "}
          {association ? `Declared benchmark: ${association.benchmark_label} (${association.benchmark_instrument_id}). No relative metric is computed and nothing is filled or aligned by assumption.`
            : "Alpha, beta, tracking error and capture ratios are not computed without a declared, verified benchmark."}
        </span>
      </StateNotice>
    );
  }
  const { association, verification, metrics, relative } = benchmark;
  const metric = (name: string) => metrics[name];
  return (
    <div className="grid gap-3" data-testid="benchmark-available">
      <p className="m-0 text-xs text-fg-muted" data-testid="benchmark-identity">
        Benchmark <strong className="text-fg">{association.benchmark_label}</strong> · {association.benchmark_instrument_id} · {association.currency} ·{" "}
        {association.return_convention.replaceAll("_", " ").toLowerCase()} · {association.valuation_frequency.toLowerCase()} ·{" "}
        {verification.aligned_periods} periods aligned by exact timestamp ({String(verification.adjustment_status).toLowerCase().replaceAll("_", " ")} prices).
        Association declared by the operator, verified against the sealed data.
      </p>
      <EquityVersusBenchmarkChart points={benchmark.chart.points} label={association.benchmark_label} />
      <div className="grid grid-cols-1 gap-3 sm:grid-cols-3" data-testid="benchmark-totals">
        {BENCHMARK_TOTALS.map((item) => (
          <div key={item.name} data-testid={`benchmark-metric-${item.name}`}>
            <Metric label={item.label} value={<ExactValue exact={metric(item.name)?.value ?? null} kind="percent" label={item.label.toLowerCase()} signed />} />
          </div>
        ))}
      </div>
      {relative?.state === "AVAILABLE" ? (
        <div className="overflow-x-auto">
          <table className="data-table pa-table" data-testid="benchmark-relative-table">
            <caption className="sr-only">Benchmark-relative statistics, annualized with {relative.periods_per_year} periods per year (declared, not verified)</caption>
            <thead><tr><th scope="col">Statistic</th><th scope="col" className="text-right">Value</th><th scope="col">Note</th></tr></thead>
            <tbody>
              {BENCHMARK_RELATIVE.map((item) => {
                const entry = metric(item.name);
                const value = entry?.value ?? null;
                return (
                  <tr key={item.name} data-testid={`benchmark-metric-${item.name}`}>
                    <th scope="row">{item.label}</th>
                    <td className="num text-right">
                      {value === null ? "UNAVAILABLE" : item.kind === "percent"
                        ? <ExactValue exact={value} kind="percent" label={item.label.toLowerCase()} signed={item.name !== "tracking_error"} />
                        : <span title={`Exact: ${value}`}>{formatRatio(value)}</span>}
                    </td>
                    <td className="text-2xs text-fg-subtle">{entry?.reason ? reasonText(entry.reason) : ""}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      ) : (
        <StateNotice tone="neutral" title="Relative statistics not computed" role="note" className="pa-unavailable">
          <span data-testid="benchmark-relative-reason">{reasonText(relative?.reason)}</span>
        </StateNotice>
      )}
      <p className="m-0 text-2xs text-fg-subtle">
        Relative statistics use {relative?.periods_per_year ?? "?"} periods per year (declared by the reader, not a property of the dataset), population estimators and a zero risk-free rate.
      </p>
    </div>
  );
}

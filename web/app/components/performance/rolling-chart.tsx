"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, Time, UTCTimestamp } from "lightweight-charts";
import { formatPercent, formatRatio } from "../../lib/format-decimal";
import {
  METRIC_LABELS, missingCount, orderedMetricNames, reasonText, rollingPoints, type Axis, type RollingWindow,
} from "../../lib/performance-analytics";

const TABLE_CAP = 500;

function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function show(kind: "percent" | "ratio", exact: string | null): string {
  if (exact === null) return "UNAVAILABLE";
  return (kind === "percent" ? formatPercent(exact) : formatRatio(exact)) ?? "UNAVAILABLE";
}

/**
 * Trailing-window analytics from the pinned rolling module, one metric at a time. A window without a value
 * (missing period, below one year for the annualized return, zero volatility ...) is a visible gap with its
 * stable reason -- never drawn as zero and never interpolated. The x axis is the window's last bar (index) or,
 * only with a verified bar timeline, its last date.
 */
export function RollingChart({ windows, metricNames, axis, initialMetric, windowLength }: {
  windows: RollingWindow[]; metricNames: string[]; axis: Axis; initialMetric?: string; windowLength: number;
}) {
  const names = useMemo(() => orderedMetricNames(metricNames), [metricNames]);
  const [metric, setMetric] = useState(names.includes(initialMetric ?? "") ? (initialMetric as string) : names[0]);
  const meta = METRIC_LABELS[metric] ?? { label: metric, kind: "ratio" as const };
  const { points, undrawable } = useMemo(() => rollingPoints(windows, metric), [windows, metric]);
  const container = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  const [selected, setSelected] = useState(points.length - 1);
  const shown = points[Math.min(Math.max(selected, 0), points.length - 1)];
  const shownWindow = windows[Math.min(Math.max(selected, 0), windows.length - 1)];
  const gaps = missingCount(points);

  useEffect(() => {
    const element = container.current;
    if (!element || points.length === 0) return;
    let disposed = false;
    let cleanup: (() => void) | undefined;
    import("lightweight-charts").then(({ LineSeries, createChart }) => {
      if (disposed) return;
      const calendar = axis === "CALENDAR_DATE";
      const line = token("--accent", "#3b82f6");
      const chart: IChartApi = createChart(element, {
        autoSize: true,
        layout: { background: { color: "transparent" }, textColor: token("--fg-subtle", "#8394a8"), fontFamily: token("--font-sans", "sans-serif"), fontSize: 11, attributionLogo: false },
        grid: { vertLines: { color: token("--line-subtle", "#1c2733") }, horzLines: { color: token("--line-subtle", "#1c2733") } },
        localization: calendar ? {} : { timeFormatter: (time: Time) => `bar ${time as number}` },
        timeScale: { borderColor: token("--line", "#263342"), rightOffset: 2, ...(calendar ? {} : { tickMarkFormatter: (time: Time) => String(time as number) }) },
        rightPriceScale: { borderColor: token("--line", "#263342") },
      });
      const series = chart.addSeries(LineSeries, {
        color: line, lineWidth: 2, title: meta.label,
        priceFormat: meta.kind === "percent" ? { type: "percent" } : { type: "price", precision: 2, minMove: 0.01 },
      });
      const timeOf = (p: (typeof points)[number]): Time => (calendar ? (p.time as Time) : (p.index as UTCTimestamp));
      series.setData(points.map((p) => (p.value === null
        ? { time: timeOf(p) }
        : { time: timeOf(p), value: meta.kind === "percent" ? p.value * 100 : p.value })));
      series.createPriceLine({ price: 0, color: token("--line", "#263342"), lineWidth: 1, lineStyle: 2, axisLabelVisible: false, title: "" });
      chart.timeScale().fitContent();
      chart.subscribeCrosshairMove((param) => {
        if (param.time === undefined) return;
        const at = points.findIndex((p) => (calendar ? p.time === param.time : p.index === (param.time as number)));
        if (at >= 0) setSelected(at);
      });
      const retheme = () => {
        chart.applyOptions({
          layout: { textColor: token("--fg-subtle", "#8394a8") },
          grid: { vertLines: { color: token("--line-subtle", "#1c2733") }, horzLines: { color: token("--line-subtle", "#1c2733") } },
          timeScale: { borderColor: token("--line", "#263342") }, rightPriceScale: { borderColor: token("--line", "#263342") },
        });
        series.applyOptions({ color: token("--accent", "#3b82f6") });
      };
      window.addEventListener("tip:theme", retheme);
      setReady(true);
      cleanup = () => {
        window.removeEventListener("tip:theme", retheme);
        chart.remove();
      };
    });
    return () => {
      disposed = true;
      cleanup?.();
    };
  }, [points, axis, meta.kind, meta.label]);

  if (windows.length === 0) return <p className="empty-notice">No rolling windows.</p>;
  const title = `Rolling ${meta.label}, ${windowLength}-period windows, ${windows.length} windows, x axis ${axis === "CALENDAR_DATE" ? "window end date" : "window end bar index"}`;
  const tableRows = points.slice(-TABLE_CAP);
  return (
    <figure className="perf-chart equity-chart ui m-0 flex min-w-0 flex-col rounded-md border border-line-subtle bg-surface-inset" data-testid="rolling-chart">
      <div className="perf-tabs" role="group" aria-label="Rolling metric">
        {names.map((name) => (
          <button key={name} type="button" className="perf-tab ui" aria-pressed={name === metric} data-metric={name}
            onClick={() => { setMetric(name); setSelected(windows.length - 1); }}>
            {METRIC_LABELS[name]?.label ?? name}
          </button>
        ))}
      </div>
      <div className="num flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-line-subtle px-3 py-2 text-xs text-fg-muted" data-testid="rolling-legend">
        <span>window <strong className="text-fg">{shownWindow.start_bar_index}–{shownWindow.end_bar_index}</strong> (bars{shownWindow.end_date ? `, ${shownWindow.start_date} → ${shownWindow.end_date}` : ""})</span>
        <span>{meta.label} <strong className="text-fg" title={shown.exact ? `Exact: ${shown.exact}` : undefined} data-testid="rolling-value">{show(meta.kind, shown.exact)}</strong></span>
        {shown.exact === null ? <span className="text-warning-fg" data-testid="rolling-gap-reason">{reasonText(shown.reason)}</span> : null}
      </div>
      <div ref={container} className="relative h-[clamp(260px,42vh,420px)] w-full overflow-visible" role="img" aria-label={title} aria-busy={!ready} />
      <div className="flex flex-wrap items-center gap-3 border-t border-line-subtle px-3 py-2 text-2xs text-fg-subtle">
        <label htmlFor="rolling-window-slider" className="font-medium text-fg-muted">Inspect window</label>
        <input id="rolling-window-slider" type="range" min={0} max={windows.length - 1} step={1} value={Math.min(selected, windows.length - 1)}
          onChange={(event) => setSelected(Number(event.target.value))}
          aria-valuetext={`Window ending at bar ${shownWindow.end_bar_index}: ${meta.label} ${show(meta.kind, shown.exact)}`} className="min-w-40 flex-1" />
      </div>
      <details className="border-t border-line-subtle px-3 py-2 text-2xs text-fg-subtle">
        <summary className="cursor-pointer font-medium text-fg-muted">Window values as a table ({Math.min(TABLE_CAP, points.length)} of {points.length} windows, latest first by end)</summary>
        <div className="table-scroll scroll-thin mt-2 max-h-72 overflow-auto" tabIndex={0} role="region" aria-label={`Rolling ${meta.label} values`}>
          <table className="wt ui">
            <thead><tr><th scope="col">Window end (bar)</th>{axis === "CALENDAR_DATE" ? <th scope="col">End date</th> : null}<th scope="col" className="r">{meta.label}</th><th scope="col">Why unavailable</th></tr></thead>
            <tbody>
              {tableRows.map((p) => (
                <tr key={p.index}>
                  <th scope="row" className="num">{p.index}</th>
                  {axis === "CALENDAR_DATE" ? <td className="num">{p.time}</td> : null}
                  <td className="r num" title={p.exact ? `Exact: ${p.exact}` : undefined}>{show(meta.kind, p.exact)}</td>
                  <td>{p.exact === null ? reasonText(p.reason) : ""}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </details>
      <figcaption className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line-subtle px-3 py-1.5 text-2xs text-fg-subtle">
        <span>Gaps ({gaps} of {points.length} windows) are windows where this metric has no value; the reason is shown above. Nothing is interpolated or drawn as zero.</span>
        {undrawable > 0 ? <span className="font-semibold text-warning-fg">{undrawable} value(s) not drawable and left out.</span> : null}
        <span>
          TradingView Lightweight Charts™ Copyright (c) 2025 TradingView, Inc.{" "}
          <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">https://www.tradingview.com/</a>
        </span>
      </figcaption>
    </figure>
  );
}

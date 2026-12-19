"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, Time, UTCTimestamp } from "lightweight-charts";
import { formatPercent, formatRatio } from "../../../lib/format-decimal";
import { plotNumber, reasonText, ROLLING_METRICS, rollingSeries, type RollingMetricName, type RollingWindow } from "../../../lib/performance-analytics";

function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

const kindOf = (name: RollingMetricName) => ROLLING_METRICS.find((metric) => metric.name === name)!.kind;
const show = (kind: "ratio" | "percent", value: string | null) => (value === null ? null : kind === "ratio" ? formatRatio(value) : formatPercent(value));

/**
 * Rolling Sharpe / Sortino / volatility / return / window drawdown, one metric at a time.
 *
 * Every number is the server's exact decimal text (computed by the pinned rolling analytics module);
 * ``plotNumber`` only places pixels. A window whose metric is unavailable is left out of the line, counted and
 * explained -- it is never drawn as zero. The x axis is the window's end date (recovered, verified bar times).
 */
export function RollingChart({ windows, assumptionsText }: { windows: RollingWindow[]; assumptionsText: string }) {
  const container = useRef<HTMLDivElement>(null);
  const [metric, setMetric] = useState<RollingMetricName>("sharpe");
  const [ready, setReady] = useState(false);
  const kind = kindOf(metric) === "ratio" ? "ratio" : "percent";
  const label = ROLLING_METRICS.find((item) => item.name === metric)!.label;
  const points = useMemo(() => rollingSeries(windows, metric), [windows, metric]);
  const drawable = useMemo(() => points.filter((point) => plotNumber(point.value) !== null), [points]);
  const hidden = points.length - drawable.length;
  const [selected, setSelected] = useState(points.length - 1);
  const shown = points[Math.min(selected, points.length - 1)];

  useEffect(() => {
    const element = container.current;
    if (!element || drawable.length === 0) return;
    let disposed = false;
    let cleanup: (() => void) | undefined;
    import("lightweight-charts").then(({ LineSeries, createChart }) => {
      if (disposed) return;
      const colors = () => ({
        line: token("--accent", "#3b82f6"), text: token("--fg-subtle", "#8394a8"),
        grid: token("--line-subtle", "#1c2733"), border: token("--line", "#263342"),
      });
      const c = colors();
      const chart: IChartApi = createChart(element, {
        autoSize: true,
        layout: { background: { color: "transparent" }, textColor: c.text, fontFamily: token("--font-sans", "sans-serif"), fontSize: 11, attributionLogo: false },
        grid: { vertLines: { color: c.grid }, horzLines: { color: c.grid } },
        timeScale: { borderColor: c.border, rightOffset: 2 },
        rightPriceScale: { borderColor: c.border },
      });
      const series = chart.addSeries(LineSeries, {
        color: c.line, lineWidth: 2,
        priceFormat: kind === "percent" ? { type: "percent" } : { type: "price", precision: 2, minMove: 0.01 }, title: label,
      });
      series.setData(drawable.map((point) => ({
        time: point.time as UTCTimestamp, value: (plotNumber(point.value) as number) * (kind === "percent" ? 100 : 1),
      })));
      chart.timeScale().fitContent();
      chart.subscribeCrosshairMove((param) => {
        if (param.time === undefined) return;
        const at = points.findIndex((point) => point.time === (param.time as Time));
        if (at >= 0) setSelected(at);
      });
      const retheme = () => {
        const next = colors();
        chart.applyOptions({
          layout: { textColor: next.text }, grid: { vertLines: { color: next.grid }, horzLines: { color: next.grid } },
          timeScale: { borderColor: next.border }, rightPriceScale: { borderColor: next.border },
        });
        series.applyOptions({ color: next.line });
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
  }, [drawable, points, kind, label]);

  const reasons = [...new Set(points.filter((point) => point.value === null).map((point) => reasonText(point.reason) || "Unavailable"))];
  return (
    <figure className="rolling-chart ui m-0 flex min-w-0 flex-col rounded-md border border-line-subtle bg-surface-inset" data-testid="rolling-chart">
      <div role="group" aria-label="Rolling metric" className="flex flex-wrap gap-1 border-b border-line-subtle px-3 py-2">
        {ROLLING_METRICS.map((item) => (
          <button key={item.name} type="button" className="pa-chip" aria-pressed={item.name === metric} data-testid={`rolling-metric-${item.name}`}
            onClick={() => { setMetric(item.name); setSelected(points.length - 1); }}>
            {item.label}
          </button>
        ))}
      </div>
      <div className="num flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-line-subtle px-3 py-2 text-xs text-fg-muted" data-testid="rolling-legend" aria-live="polite">
        <span>window ending <strong className="text-fg">{shown?.date ?? "n/a"}</strong> (bar {shown?.endBar ?? "n/a"})</span>
        <span>{label} <strong className="text-fg" title={`Exact: ${shown?.value ?? "unavailable"}`}>{show(kind, shown?.value ?? null) ?? "UNAVAILABLE"}</strong></span>
        {shown && shown.value === null ? <span className="text-warning-fg">{reasonText(shown.reason) || "Unavailable"}</span> : null}
      </div>
      {drawable.length > 0 ? (
        <div ref={container} className="relative h-[clamp(240px,40vh,380px)] w-full overflow-visible" role="img"
          aria-label={`${label} over trailing windows, ${drawable.length} windows. ${assumptionsText}`} aria-busy={!ready} />
      ) : <p className="empty-notice m-3">No window has a value for this metric: {reasons.join("; ") || "unavailable"}.</p>}
      <div className="flex flex-wrap items-center gap-3 border-t border-line-subtle px-3 py-2 text-2xs text-fg-subtle">
        <label htmlFor="rolling-window-slider" className="font-medium text-fg-muted">Inspect window</label>
        <input id="rolling-window-slider" type="range" min={0} max={Math.max(0, points.length - 1)} step={1} value={Math.min(selected, points.length - 1)}
          onChange={(event) => setSelected(Number(event.target.value))} className="min-w-40 flex-1"
          aria-valuetext={`Window ending ${shown?.date ?? "unavailable"}: ${label} ${show(kind, shown?.value ?? null) ?? "unavailable"}`} />
      </div>
      <figcaption className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line-subtle px-3 py-1.5 text-2xs text-fg-subtle">
        <span>{assumptionsText} Trailing windows only; no partial window.</span>
        {hidden > 0 ? <span className="font-semibold text-warning-fg" data-testid="rolling-hidden">{hidden} window(s) without a value left out ({reasons.join("; ")}); never drawn as zero.</span> : null}
        <span>
          TradingView Lightweight Charts™ Copyright (c) 2025 TradingView, Inc.{" "}
          <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">https://www.tradingview.com/</a>
        </span>
      </figcaption>
    </figure>
  );
}

"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { IChartApi, Time, UTCTimestamp } from "lightweight-charts";
import { decimalText } from "../../lib/decimal-text";
import { formatEquityMultiple, formatExposure, formatPercent } from "../../lib/format-decimal";
import { plotNumber, type EquityPoint } from "../../lib/trade-explorer";

function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function palette() {
  return {
    equity: token("--accent", "#3b82f6"),
    realized: token("--fg-subtle", "#8394a8"),
    drawdown: token("--negative", "#ef4444"),
    text: token("--fg-subtle", "#8394a8"),
    grid: token("--line-subtle", "#1c2733"),
    border: token("--line", "#263342"),
  };
}

/**
 * Strategy equity (marked at every bar close, open exposure included), the closed-trade realized balance
 * (a separate, dashed line that is NOT mark-to-market) and drawdown from the declared bar-close series.
 *
 * The x coordinate is the bar index: the persisted evidence has no per-bar timestamp and none is invented,
 * so the axis formatter prints "bar N". Every value a reader sees is the evidence's exact decimal text;
 * ``plotNumber`` only places pixels, and a point it cannot convert is left out and counted -- never zero.
 */
export function EquityDrawdownChart({ points, title }: { points: EquityPoint[]; title: string }) {
  const container = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [ready, setReady] = useState(false);
  const [selected, setSelected] = useState(points.length - 1);

  const undrawable = useMemo(
    () => points.filter((p) => plotNumber(p.strategy_equity) === null || plotNumber(p.drawdown) === null || plotNumber(p.realized_balance) === null).length,
    [points],
  );

  useEffect(() => {
    const element = container.current;
    if (!element || points.length === 0) return;
    let disposed = false;
    let cleanup: (() => void) | undefined;
    import("lightweight-charts").then(({ AreaSeries, LineSeries, LineType, createChart }) => {
      if (disposed) return;
      const colors = palette();
      const chart = createChart(element, {
        autoSize: true,
        layout: { background: { color: "transparent" }, textColor: colors.text, fontFamily: token("--font-sans", "sans-serif"), fontSize: 11, attributionLogo: false },
        grid: { vertLines: { color: colors.grid }, horzLines: { color: colors.grid } },
        localization: { timeFormatter: (time: Time) => `bar ${time as number}` },
        timeScale: { borderColor: colors.border, rightOffset: 2, tickMarkFormatter: (time: Time) => String(time as number) },
        rightPriceScale: { borderColor: colors.border },
      });
      chartRef.current = chart;
      const equity = chart.addSeries(LineSeries, { color: colors.equity, lineWidth: 2, priceFormat: { type: "price", precision: 4, minMove: 0.0001 }, title: "equity" }, 0);
      const realized = chart.addSeries(LineSeries, { color: colors.realized, lineWidth: 1, lineStyle: 2, lineType: LineType.WithSteps, priceFormat: { type: "price", precision: 4, minMove: 0.0001 }, title: "realized", lastValueVisible: false }, 0);
      const drawdown = chart.addSeries(AreaSeries, { lineColor: colors.drawdown, topColor: "transparent", bottomColor: `${colors.drawdown}55`, priceFormat: { type: "percent" }, title: "drawdown" }, 1);
      const draw = (series: typeof equity, pick: (p: EquityPoint) => string, scale = 1) => {
        const data = [];
        for (const point of points) {
          const value = plotNumber(pick(point));
          if (value !== null) data.push({ time: point.bar_index as UTCTimestamp, value: value * scale });
        }
        series.setData(data);
      };
      draw(equity, (p) => p.strategy_equity);
      draw(realized, (p) => p.realized_balance);
      draw(drawdown as unknown as typeof equity, (p) => p.drawdown, 100);
      chart.timeScale().fitContent();
      chart.subscribeCrosshairMove((param) => {
        if (param.time !== undefined) setSelected(Math.min(points.length - 1, Math.max(0, param.time as number)));
      });
      function retheme() {
        const next = palette();
        chart.applyOptions({
          layout: { textColor: next.text },
          grid: { vertLines: { color: next.grid }, horzLines: { color: next.grid } },
          timeScale: { borderColor: next.border }, rightPriceScale: { borderColor: next.border },
        });
        equity.applyOptions({ color: next.equity });
        realized.applyOptions({ color: next.realized });
        drawdown.applyOptions({ lineColor: next.drawdown, bottomColor: `${next.drawdown}55` });
      }
      window.addEventListener("tip:theme", retheme);
      setReady(true);
      cleanup = () => {
        window.removeEventListener("tip:theme", retheme);
        chartRef.current = null;
        chart.remove();
      };
    });
    return () => {
      disposed = true;
      cleanup?.();
    };
  }, [points]);

  if (points.length === 0) return <p className="empty-notice">No equity points to draw.</p>;
  const shown = points[Math.min(selected, points.length - 1)];
  return (
    <figure className="equity-chart ui m-0 flex min-w-0 flex-col rounded-md border border-line-subtle bg-surface-inset" data-testid="equity-chart">
      <div className="num flex flex-wrap items-center gap-x-5 gap-y-1 border-b border-line-subtle px-3 py-2 text-xs text-fg-muted" data-testid="equity-legend">
        <span>bar <strong className="text-fg">{shown.bar_index}</strong></span>
        <span>exposure <strong className="text-fg" title={`Exact: ${decimalText(shown.exposure)}`}>{formatExposure(shown.exposure) ?? "UNAVAILABLE"}</strong></span>
        <span><i className="legend-swatch" style={{ background: "var(--accent)" }} aria-hidden="true" />equity <strong className="text-fg" title={`Exact: ${decimalText(shown.strategy_equity)}`}>{formatEquityMultiple(shown.strategy_equity) ?? "UNAVAILABLE"}</strong></span>
        <span><i className="legend-swatch legend-swatch-dashed" aria-hidden="true" />realized (closed trades only) <strong className="text-fg" title={`Exact: ${decimalText(shown.realized_balance)}`}>{formatEquityMultiple(shown.realized_balance) ?? "UNAVAILABLE"}</strong></span>
        <span><i className="legend-swatch" style={{ background: "var(--negative)" }} aria-hidden="true" />drawdown <strong className="text-negative-fg" title={`Exact: ${decimalText(shown.drawdown)}`}>{formatPercent(shown.drawdown) ?? "UNAVAILABLE"}</strong></span>
        <span className="text-fg-subtle">exact values: hover, or see Exact canonical values below</span>
      </div>
      <div ref={container} className="relative h-[clamp(340px,58vh,580px)] w-full overflow-visible" role="img" aria-label={title} aria-busy={!ready} />
      <div className="flex flex-wrap items-center gap-3 border-t border-line-subtle px-3 py-2 text-2xs text-fg-subtle">
        <label htmlFor="equity-bar-slider" className="font-medium text-fg-muted">Inspect bar</label>
        <input
          id="equity-bar-slider" type="range" min={0} max={points.length - 1} step={1} value={Math.min(selected, points.length - 1)}
          onChange={(event) => setSelected(Number(event.target.value))}
          aria-valuetext={`Bar ${shown.bar_index}: equity ${formatEquityMultiple(shown.strategy_equity) ?? "unavailable"}, drawdown ${formatPercent(shown.drawdown) ?? "unavailable"}`}
          className="min-w-40 flex-1"
        />
      </div>
      <figcaption className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line-subtle px-3 py-1.5 text-2xs text-fg-subtle">
        <span>X axis is the bar index (no per-bar timestamp is recorded). Equity is marked at bar closes only; intraperiod drawdown is unavailable.</span>
        {undrawable > 0 ? <span className="font-semibold text-warning-fg">{undrawable} point(s) not drawable and left out (never drawn as zero).</span> : null}
        <span>
          TradingView Lightweight Charts™ Copyright (c) 2025 TradingView, Inc.{" "}
          <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">https://www.tradingview.com/</a>
        </span>
      </figcaption>
    </figure>
  );
}

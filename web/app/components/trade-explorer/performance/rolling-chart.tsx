"use client";

import React, { useMemo, useState } from "react";
import type { Time, UTCTimestamp } from "lightweight-charts";
import { cn } from "../../../lib/cn";
import { formatPercent, formatRatio, formatShare } from "../../../lib/format-decimal";
import { plotNumber, reasonText, ROLLING_METRICS, rollingSeries, type RollingMetricName, type RollingWindow } from "../../../lib/performance-analytics";
import { themeColor } from "../../../lib/theme-colors";
import { CHART_CANVAS, ChartFrame, LegendItem, useThemedChart, type ChartSetup } from "../chart-frame";

/**
 * Rolling Sharpe / Sortino / volatility / return / window drawdown, one metric at a time.
 *
 * Every number is the server's exact decimal text (computed by the pinned rolling analytics module);
 * ``plotNumber`` only places pixels. A window whose metric is unavailable is left out of the line, counted and
 * explained -- it is never drawn as zero. The x axis is the window's end date (recovered, verified bar times).
 */
export function RollingChart({ windows, assumptionsText }: { windows: RollingWindow[]; assumptionsText: string }) {
  const [metric, setMetric] = useState<RollingMetricName>("sharpe");
  const { kind, label } = ROLLING_METRICS.find((item) => item.name === metric)!;
  const show = (value: string | null) => value === null ? null : kind === "ratio" ? formatRatio(value) : metric === "annualized_volatility" ? formatShare(value) : formatPercent(value);
  const points = useMemo(() => rollingSeries(windows, metric), [windows, metric]);
  const drawable = useMemo(() => points.filter((point) => plotNumber(point.value) !== null), [points]);
  const hidden = points.length - drawable.length;
  const [selected, setSelected] = useState(points.length - 1);
  const index = Math.min(selected, points.length - 1);
  const shown = points[index];

  const setup = useMemo<ChartSetup | null>(() => drawable.length === 0 ? null : (chart, { LineSeries }) => {
    const series = chart.addSeries(LineSeries, {
      color: themeColor("--accent", "#3b82f6"), lineWidth: 2,
      priceFormat: kind === "percent" ? { type: "percent" } : { type: "price", precision: 2, minMove: 0.01 },
    });
    series.setData(drawable.map((point) => ({
      time: point.time as UTCTimestamp, value: (plotNumber(point.value) as number) * (kind === "percent" ? 100 : 1),
    })));
    chart.subscribeCrosshairMove((param) => {
      if (param.time === undefined) return;
      const at = points.findIndex((point) => point.time === (param.time as Time));
      if (at >= 0) setSelected(at);
    });
    return () => series.applyOptions({ color: themeColor("--accent", "#3b82f6") });
  }, [drawable, points, kind]);
  const { container, ready } = useThemedChart(setup);

  const reasons = [...new Set(points.filter((point) => point.value === null).map((point) => reasonText(point.reason) || "Unavailable"))];
  return (
    <ChartFrame testId="rolling-chart"
      controls={
        <div role="group" aria-label="Figure to show" className="flex flex-wrap gap-1 pb-3">
          {ROLLING_METRICS.map((item) => (
            <button key={item.name} type="button" aria-pressed={item.name === metric} data-testid={`rolling-metric-${item.name}`}
              onClick={() => { setMetric(item.name); setSelected(points.length - 1); }}
              className={cn("ui h-7 cursor-pointer rounded-md border px-2.5 text-xs", item.name === metric ? "border-accent bg-accent-soft font-medium text-fg" : "border-line bg-surface text-fg-muted hover:text-fg")}>
              {item.label}
            </button>
          ))}
        </div>
      }
      legend={<>
        <LegendItem label="Window ending" value={shown ? `${shown.date}, bar ${shown.endBar}` : null} />
        <LegendItem label={label} line="accent" value={show(shown?.value ?? null)} exact={shown?.value ?? "unavailable"} />
        {shown && shown.value === null ? <span className="text-warning-fg">{reasonText(shown.reason) || "Unavailable"}</span> : null}
      </>}
      slider={{ id: "rolling-window-slider", label: "Inspect window", count: points.length, value: index, onChange: setSelected,
        valueText: `Window ending ${shown?.date ?? "unavailable"}: ${label} ${show(shown?.value ?? null) ?? "unavailable"}` }}
      notes={<>
        <span>{assumptionsText} Only full windows are drawn.</span>
        {hidden > 0 ? <span className="font-medium text-warning-fg" data-testid="rolling-hidden">{hidden} windows have no value and are left out, never drawn as zero ({reasons.join("; ")}).</span> : null}
      </>}>
      {drawable.length > 0
        ? <div ref={container} className={CHART_CANVAS} role="img" aria-label={`${label} over moving windows, ${drawable.length} windows. ${assumptionsText}`} aria-busy={!ready} />
        : <p className="ui m-0 text-sm text-fg-muted">No window has a value for this figure: {reasons.join("; ") || "unavailable"}.</p>}
    </ChartFrame>
  );
}

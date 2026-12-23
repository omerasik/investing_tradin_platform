"use client";

import React, { useMemo, useState } from "react";
import type { Time, UTCTimestamp } from "lightweight-charts";
import { decimalText } from "../../lib/decimal-text";
import { formatEquityMultiple, formatPercent, formatShare } from "../../lib/format-decimal";
import { plotNumber, type EquityPoint } from "../../lib/trade-explorer";
import { themeColor, withAlpha } from "../../lib/theme-colors";
import { CHART_CANVAS, ChartFrame, LegendItem, useThemedChart, type ChartSetup } from "./chart-frame";

const palette = () => ({
  equity: themeColor("--accent", "#3b82f6"), realized: themeColor("--fg-subtle", "#8394a8"), drawdown: themeColor("--negative", "#ef4444"),
});

/**
 * Strategy equity (marked at every bar close, open exposure included), the closed-trade realized balance
 * (a separate, dashed line that is NOT mark-to-market) and drawdown from the declared bar-close series.
 *
 * The x coordinate is the bar index: the persisted evidence has no per-bar timestamp and none is invented,
 * so the axis formatter prints "bar N". Every value a reader sees is the evidence's exact decimal text;
 * ``plotNumber`` only places pixels, and a point it cannot convert is left out and counted -- never zero.
 */
export function EquityDrawdownChart({ points, title }: { points: EquityPoint[]; title: string }) {
  const [selected, setSelected] = useState(points.length - 1);
  const undrawable = useMemo(
    () => points.filter((p) => plotNumber(p.strategy_equity) === null || plotNumber(p.drawdown) === null || plotNumber(p.realized_balance) === null).length,
    [points],
  );
  const setup = useMemo<ChartSetup | null>(() => points.length === 0 ? null : (chart, { AreaSeries, LineSeries, LineType }) => {
    const colors = palette();
    const value = { type: "price", precision: 4, minMove: 0.0001 } as const;
    chart.applyOptions({
      localization: { timeFormatter: (time: Time) => `bar ${time as number}` },
      timeScale: { tickMarkFormatter: (time: Time) => String(time as number) },
    });
    const equity = chart.addSeries(LineSeries, { color: colors.equity, lineWidth: 2, priceFormat: value }, 0);
    const realized = chart.addSeries(LineSeries, { color: colors.realized, lineWidth: 1, lineStyle: 2, lineType: LineType.WithSteps, priceFormat: value, lastValueVisible: false, priceLineVisible: false }, 0);
    const drawdown = chart.addSeries(AreaSeries, { lineColor: colors.drawdown, topColor: "transparent", bottomColor: withAlpha(colors.drawdown, 0.33), priceFormat: { type: "percent" }, priceLineVisible: false }, 1);
    chart.panes()[1]?.setStretchFactor(0.5);
    const data = (pick: (p: EquityPoint) => string, scale = 1) => points.flatMap((point) => {
      const number = plotNumber(pick(point));
      return number === null ? [] : [{ time: point.bar_index as UTCTimestamp, value: number * scale }];
    });
    equity.setData(data((p) => p.strategy_equity));
    realized.setData(data((p) => p.realized_balance));
    drawdown.setData(data((p) => p.drawdown, 100));
    chart.subscribeCrosshairMove((param) => {
      if (param.time !== undefined) setSelected(Math.min(points.length - 1, Math.max(0, param.time as number)));
    });
    return () => {
      const next = palette();
      equity.applyOptions({ color: next.equity });
      realized.applyOptions({ color: next.realized });
      drawdown.applyOptions({ lineColor: next.drawdown, bottomColor: withAlpha(next.drawdown, 0.33) });
    };
  }, [points]);
  const { container, ready } = useThemedChart(setup);

  if (points.length === 0) return <p className="ui m-0 text-fg-muted">No value is recorded for any bar.</p>;
  const index = Math.min(selected, points.length - 1);
  const shown = points[index];
  return (
    <ChartFrame testId="equity-chart"
      legend={<>
        <LegendItem label="Bar" value={String(shown.bar_index)} />
        <LegendItem label="Value" line="accent" value={formatEquityMultiple(shown.strategy_equity)} exact={decimalText(shown.strategy_equity)} />
        <LegendItem label="Closed trades only" line="dashed" value={formatEquityMultiple(shown.realized_balance)} exact={decimalText(shown.realized_balance)} />
        <LegendItem label="Below its peak" line="negative" value={formatPercent(shown.drawdown)} exact={decimalText(shown.drawdown)} />
        <LegendItem label="Position" value={formatShare(shown.exposure)} exact={decimalText(shown.exposure)} />
      </>}
      slider={{ id: "equity-bar-slider", label: "Inspect bar", count: points.length, value: index, onChange: setSelected,
        valueText: `Bar ${shown.bar_index}: value ${formatEquityMultiple(shown.strategy_equity) ?? "unavailable"}, below its peak ${formatPercent(shown.drawdown) ?? "unavailable"}` }}
      notes={<>
        <span>The bottom line counts bars, because the time of each bar is not stored. Falls inside a bar are not visible.</span>
        {undrawable > 0 ? <span className="font-medium text-warning-fg">{undrawable} bars could not be drawn and are left out, never drawn as zero.</span> : null}
      </>}>
      <div ref={container} className={CHART_CANVAS} role="img" aria-label={title} aria-busy={!ready} />
    </ChartFrame>
  );
}

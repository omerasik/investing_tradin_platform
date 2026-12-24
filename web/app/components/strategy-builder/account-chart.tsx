"use client";

import React, { useMemo, useState } from "react";
import type { UTCTimestamp } from "lightweight-charts";
import { formatPrice, readableTimestamp } from "../../lib/format-decimal";
import type { StrategyTest } from "../../lib/strategy-builder";
import { themeColor } from "../../lib/theme-colors";
import { plotNumber } from "../../lib/trade-explorer";
import { CHART_CANVAS, ChartFrame, LegendItem, useThemedChart, type ChartSetup } from "../trade-explorer/chart-frame";

const palette = () => ({ strategy: themeColor("--accent", "#3b82f6"), hold: themeColor("--fg-subtle", "#8394a8") });

/** The account under the rules next to the simple alternative, at the closes the server sent. The numbers shown are its text. */
export function AccountChart({ points, other = "Buy and hold", own = "Your rules", note = "Account value at candle closes in the first part, after costs. Falls inside a candle are not visible." }: { points: StrategyTest["curve"]; other?: string; own?: string; note?: string }) {
  const [selected, setSelected] = useState(points.length - 1);
  const setup = useMemo<ChartSetup>(() => (chart, { LineSeries }) => {
    const colors = palette();
    const strategy = chart.addSeries(LineSeries, { color: colors.strategy, lineWidth: 2, priceLineVisible: false });
    const hold = chart.addSeries(LineSeries, { color: colors.hold, lineWidth: 1, lineStyle: 2, priceLineVisible: false, lastValueVisible: false });
    const seconds = points.map((point) => Math.floor(Date.parse(point.at) / 1000));
    const data = (key: "strategy" | "hold") => points.flatMap((point, i) => {
      const value = plotNumber(point[key]);
      return value === null ? [] : [{ time: seconds[i] as UTCTimestamp, value }];
    });
    strategy.setData(data("strategy"));
    hold.setData(data("hold"));
    chart.subscribeCrosshairMove((param) => {
      const index = param.time === undefined ? -1 : seconds.indexOf(param.time as number);
      if (index >= 0) setSelected(index);
    });
    return () => { const next = palette(); strategy.applyOptions({ color: next.strategy }); hold.applyOptions({ color: next.hold }); };
  }, [points]);
  const { container, ready } = useThemedChart(setup);
  const index = Math.min(selected, points.length - 1);
  const shown = points[index];
  const at = readableTimestamp(shown.at)?.text ?? shown.at;
  return (
    <ChartFrame testId="account-chart"
      legend={<>
        <LegendItem label="" value={at} />
        <LegendItem label={own} line="accent" value={formatPrice(shown.strategy)} />
        <LegendItem label={other} line="dashed" value={formatPrice(shown.hold)} />
      </>}
      slider={{ id: "account-slider", label: "Inspect a day", count: points.length, value: index, onChange: setSelected,
        valueText: `${at}: ${own.toLowerCase()} ${formatPrice(shown.strategy) ?? "unavailable"}, ${other.toLowerCase()} ${formatPrice(shown.hold) ?? "unavailable"}` }}
      notes={<span>{note}</span>}>
      <div ref={container} className={CHART_CANVAS} role="img" aria-label={`Account value: ${own.toLowerCase()} and ${other.toLowerCase()}`} aria-busy={!ready} />
    </ChartFrame>
  );
}

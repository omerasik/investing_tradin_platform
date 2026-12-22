"use client";

import React, { useEffect, useRef, useState } from "react";
import type { ChartOptions, DeepPartial, IChartApi } from "lightweight-charts";
import { onThemeChange, themeColor, themeFont } from "../../lib/theme-colors";
import { ChartCredit } from "./explorer-parts";

/** Adds the series to a new chart and returns how to recolour them when the theme changes. */
export type ChartSetup = (chart: IChartApi, library: typeof import("lightweight-charts")) => () => void;

function chrome(): DeepPartial<ChartOptions> {
  const grid = themeColor("--line-subtle", "#1c2733");
  const border = themeColor("--line", "#263342");
  return {
    layout: { textColor: themeColor("--fg-subtle", "#8394a8") },
    grid: { vertLines: { color: grid }, horzLines: { color: grid } },
    timeScale: { borderColor: border },
    rightPriceScale: { borderColor: border },
  };
}

/** One chart in the page's own colours, rebuilt when ``setup`` changes. ``setup`` must be memoised by the caller. */
export function useThemedChart(setup: ChartSetup | null) {
  const container = useRef<HTMLDivElement>(null);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const element = container.current;
    if (!element || !setup) return;
    let disposed = false;
    let cleanup: (() => void) | undefined;
    import("lightweight-charts").then((library) => {
      if (disposed) return;
      const chart = library.createChart(element, {
        autoSize: true,
        layout: { background: { color: "transparent" }, fontFamily: themeFont(), fontSize: 11, attributionLogo: false },
        timeScale: { rightOffset: 2 },
      });
      chart.applyOptions(chrome());
      const recolour = setup(chart, library);
      chart.timeScale().fitContent();
      const stopTheme = onThemeChange(() => { chart.applyOptions(chrome()); recolour(); });
      setReady(true);
      cleanup = () => { stopTheme(); chart.remove(); };
    });
    return () => { disposed = true; cleanup?.(); };
  }, [setup]);
  return { container, ready };
}

/** One labelled value of the inspected point. The swatch repeats the line's own style, so colour is never alone. */
export function LegendItem({ label, value, exact, line }: {
  label: string; value: string | null; exact?: string | null; line?: "accent" | "dashed" | "negative" | "muted";
}) {
  const swatch = line && { accent: "bg-accent", negative: "bg-negative", muted: "bg-fg-muted", dashed: "legend-swatch-dashed" }[line];
  return (
    <span className="whitespace-nowrap">
      {swatch ? <i className={`legend-swatch ${swatch}`} aria-hidden="true" /> : null}
      {label} <strong className="font-medium text-fg" title={exact ? `Exact: ${exact}` : undefined}>{value ?? "Unavailable"}</strong>
    </span>
  );
}

/** Legend, drawing, keyboard slider and notes of one chart. */
export function ChartFrame({ testId, controls, legend, children, slider, notes }: {
  testId: string; controls?: React.ReactNode; legend: React.ReactNode; children: React.ReactNode;
  slider: { id: string; label: string; count: number; value: number; onChange: (index: number) => void; valueText: string };
  notes: React.ReactNode;
}) {
  return (
    <figure className="explorer-chart ui m-0 flex min-w-0 flex-col" data-testid={testId}>
      {controls}
      <div className="num flex flex-wrap items-center gap-x-5 gap-y-1 pb-2 text-sm text-fg-muted" data-testid={`${testId.replace(/-chart$/, "")}-legend`}>{legend}</div>
      {children}
      <div className="flex items-center gap-3 pt-2 text-xs text-fg-muted">
        <label htmlFor={slider.id} className="shrink-0">{slider.label}</label>
        <input id={slider.id} type="range" min={0} max={Math.max(0, slider.count - 1)} step={1} value={slider.value}
          onChange={(event) => slider.onChange(Number(event.target.value))} aria-valuetext={slider.valueText} className="ui h-6 min-w-40 flex-1 accent-accent-solid" />
      </div>
      <figcaption className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-1 pt-2 text-xs text-fg-muted">{notes}<ChartCredit /></figcaption>
    </figure>
  );
}

export const CHART_CANVAS = "relative h-[clamp(18rem,45vh,28rem)] w-full overflow-visible";

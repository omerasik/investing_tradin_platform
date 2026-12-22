"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { CandlestickData, HistogramData, IChartApi, ISeriesApi, LineData, SeriesMarker, Time, UTCTimestamp, WhitespaceData } from "lightweight-charts";
import { Maximize2, Minimize2, MoveRight, Scan, ZoomIn, ZoomOut } from "lucide-react";
import { decimalText } from "../lib/decimal-text";
import { cn } from "../lib/cn";
import { formatPrice, formatRatio } from "../lib/format-decimal";
import { indicatorOption, indicatorTitle, lineReasonAt, segmentLeavesPoint, type Indicator } from "../lib/chart-indicators";

/** One drawn candle. Every value a reader sees is this exact decimal text; floats only place pixels. */
export type MarketChartPoint = {
  open_at: string;
  close_at: string | null;
  open: string;
  high: string;
  low: string;
  close: string;
  volume: string;
  bar_count: number;
  /** ``null`` when the frame declares no bar interval (completeness unknowable). */
  expected_bar_count: number | null;
  complete: boolean | null;
};

/** A recorded annotation (a ledger entry or exit) placed on the candle that contains its instant. */
export type MarketChartMarker = {
  /** ``open_at`` of the containing candle -- the only coordinate the chart needs. */
  candle_open_at: string;
  kind: "ENTRY" | "EXIT";
  /** Legend text: the recorded price exactly as the ledger states it. */
  text: string;
};

const NO_ANNOTATIONS: MarketChartMarker[] = [];
const NO_INDICATORS: Indicator[] = [];

/** Colour follows the indicator, never its position. Dashes and labels carry identity without colour. */
const LINE_STYLE: Record<string, { color: string; swatch: string; dash: 0 | 1 | 2; width: 1 | 2 }> = {
  "sma.sma": { color: "--series-1", swatch: "bg-[var(--series-1)]", dash: 0, width: 2 },
  "ema.ema": { color: "--series-2", swatch: "bg-[var(--series-2)]", dash: 0, width: 2 },
  "bollinger.middle": { color: "--series-3", swatch: "bg-[var(--series-3)]", dash: 1, width: 1 },
  "bollinger.upper": { color: "--series-3", swatch: "bg-[var(--series-3)]", dash: 0, width: 1 },
  "bollinger.lower": { color: "--series-3", swatch: "bg-[var(--series-3)]", dash: 0, width: 1 },
  "vwap.vwap": { color: "--fg", swatch: "bg-fg", dash: 2, width: 2 },
  "rsi.rsi": { color: "--series-1", swatch: "bg-[var(--series-1)]", dash: 0, width: 2 },
  "macd.macd": { color: "--series-1", swatch: "bg-[var(--series-1)]", dash: 0, width: 2 },
  "macd.signal": { color: "--series-2", swatch: "bg-[var(--series-2)]", dash: 0, width: 2 },
  "macd.histogram": { color: "--fg-subtle", swatch: "bg-fg-subtle", dash: 0, width: 1 },
  "atr.atr": { color: "--series-1", swatch: "bg-[var(--series-1)]", dash: 0, width: 2 },
};
/** Each own pane adds height, so the candles never shrink to make room. */
const CANVAS_HEIGHT = [
  "h-[clamp(340px,56vh,620px)]", "h-[clamp(450px,70vh,760px)]", "h-[clamp(560px,84vh,900px)]", "h-[clamp(670px,98vh,1040px)]",
] as const;

/** Axis decimals for a pane, from the size of its values. Axis labels only: the legend shows the server's text. */
function axisPrecision(values: (string | null)[]): number {
  const largest = values.reduce((max, value) => Math.max(max, Math.abs(Number(value ?? 0))), 0);
  return largest >= 10 || largest === 0 ? 2 : largest >= 0.1 ? 4 : 8;
}

/** Never more empty slots than this are drawn for gaps; the gap list still names every one. */
const MAX_WHITESPACE = 5_000;

function seconds(iso: string): UTCTimestamp {
  return Math.floor(Date.parse(iso) / 1000) as UTCTimestamp;
}

function utcLabel(time: number, withSeconds = false): string {
  const iso = new Date(time * 1000).toISOString();
  return `${iso.slice(0, 10)} ${iso.slice(11, withSeconds ? 19 : 16)} UTC`;
}

function token(name: string, fallback: string): string {
  const value = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  return value || fallback;
}

function withAlpha(hex: string, alpha: number): string {
  const match = /^#([0-9a-f]{6})$/i.exec(hex);
  if (!match) return hex;
  const value = parseInt(match[1], 16);
  return `rgba(${(value >> 16) & 255}, ${(value >> 8) & 255}, ${value & 255}, ${alpha})`;
}

function palette() {
  return {
    up: token("--positive", "#22c55e"),
    down: token("--negative", "#ef4444"),
    partial: token("--warning", "#f59e0b"),
    text: token("--fg-subtle", "#8394a8"),
    grid: token("--line-subtle", "#1c2733"),
    border: token("--line", "#263342"),
    crosshair: token("--fg-subtle", "#8394a8"),
  };
}

const TOOL = "ui inline-flex h-7 cursor-pointer items-center gap-1.5 rounded-md border border-transparent bg-transparent px-2 text-xs font-medium text-fg-muted hover:bg-surface-2 hover:text-fg [&_svg]:size-3.5";

/**
 * Candlestick + volume chart of recorded bars. The library is loaded on demand (its own chunk), the
 * colours follow the theme tokens, and nothing here computes a financial value: the legend shows the
 * backend's decimal text for the hovered candle, and gaps stay empty slots, never filled.
 */
export function MarketChart({
  points,
  stepSeconds,
  title,
  annotations = NO_ANNOTATIONS,
  indicators = NO_INDICATORS,
}: {
  points: MarketChartPoint[];
  /** Server-calculated lines, one value or one reason per point (already checked against these points). */
  indicators?: Indicator[];
  annotations?: MarketChartMarker[];
  /** The candle width in seconds; ``null`` for count-based buckets (gaps then cannot be drawn). */
  stepSeconds: number | null;
  title: string;
}) {
  const figure = useRef<HTMLElement>(null);
  const container = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const [hovered, setHovered] = useState<{ time: number; index: number | null } | null>(null);
  const [ready, setReady] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);

  const byTime = useMemo(() => new Map(points.map((point, index) => [seconds(point.open_at), index])), [points]);

  useEffect(() => {
    const element = container.current;
    if (!element || points.length === 0) return;
    let disposed = false;
    let cleanup: (() => void) | undefined;
    import("lightweight-charts").then(({ CandlestickSeries, HistogramSeries, LineSeries, createChart, createSeriesMarkers, createTextWatermark }) => {
      if (disposed) return;
      const colors = palette();
      const chart = createChart(element, {
        autoSize: true,
        layout: {
          background: { color: "transparent" }, textColor: colors.text, fontFamily: token("--font-sans", "sans-serif"), fontSize: 11,
          // The built-in logo injects a <style> element (refused by the CSP) and puts this page's
          // URL in its outbound link; the figure carries a static attribution instead.
          attributionLogo: false,
        },
        grid: { vertLines: { color: colors.grid }, horzLines: { color: colors.grid } },
        crosshair: {
          mode: 0,
          vertLine: { color: colors.crosshair, labelBackgroundColor: colors.border },
          horzLine: { color: colors.crosshair, labelBackgroundColor: colors.border },
        },
        localization: { timeFormatter: (time: Time) => utcLabel(time as number) },
        timeScale: { timeVisible: stepSeconds === null || stepSeconds < 86_400, secondsVisible: false, borderColor: colors.border, rightOffset: 4 },
        rightPriceScale: { borderColor: colors.border, scaleMargins: { top: 0.08, bottom: 0.24 } },
      });
      chartRef.current = chart;
      const series = chart.addSeries(CandlestickSeries, {
        upColor: colors.up, downColor: colors.down, wickUpColor: colors.up, wickDownColor: colors.down, borderVisible: false,
        priceFormat: { type: "price", precision: 2, minMove: 0.01 },
      });
      // Volume on its own overlay scale in the lower fifth; the recorded value, drawn only.
      const volume = chart.addSeries(HistogramSeries, {
        priceScaleId: "volume", priceFormat: { type: "volume" }, lastValueVisible: false, priceLineVisible: false,
      });
      chart.priceScale("volume").applyOptions({ scaleMargins: { top: 0.8, bottom: 0 } });

      const data: (CandlestickData<Time> | WhitespaceData<Time>)[] = [];
      const volumes: (HistogramData<Time> | WhitespaceData<Time>)[] = [];
      const markers: SeriesMarker<Time>[] = [];
      let whitespace = 0;
      let previous: number | null = null;
      for (const point of points) {
        const time = seconds(point.open_at);
        if (stepSeconds !== null && previous !== null && time - previous > stepSeconds) {
          const missing = (time - previous) / stepSeconds - 1;
          // Empty slots keep the time axis honest; no value is ever drawn in them.
          for (let slot = 1; slot <= missing && whitespace < MAX_WHITESPACE; slot += 1, whitespace += 1) {
            const empty = { time: (previous + slot * stepSeconds) as UTCTimestamp };
            data.push(empty);
            volumes.push(empty);
          }
          markers.push({ time, position: "aboveBar", shape: "arrowDown", color: colors.partial, text: `gap ${missing}` });
        }
        const rising = Number(point.close) >= Number(point.open);
        const candle: CandlestickData<Time> = {
          time, open: Number(point.open), high: Number(point.high), low: Number(point.low), close: Number(point.close),
        };
        if (point.complete === false) {
          Object.assign(candle, { color: "transparent", borderColor: colors.partial, wickColor: colors.partial });
        }
        data.push(candle);
        volumes.push({ time, value: Number(point.volume), color: withAlpha(rising ? colors.up : colors.down, 0.35) });
        previous = time;
      }
      for (const annotation of annotations) {
        const time = seconds(annotation.candle_open_at);
        markers.push(annotation.kind === "ENTRY"
          ? { time, position: "belowBar", shape: "arrowUp", color: colors.up, text: annotation.text }
          : { time, position: "aboveBar", shape: "arrowDown", color: colors.down, text: annotation.text });
      }
      markers.sort((a, b) => (a.time as number) - (b.time as number));
      series.setData(data);
      volume.setData(volumes);
      if (markers.length > 0) createSeriesMarkers(series, markers);

      const drawn: { series: ISeriesApi<"Line"> | ISeriesApi<"Histogram">; color: string }[] = [];
      const relabel: ((color: string) => void)[] = [];
      let pane = 0;
      for (const indicator of indicators) {
        const own = indicatorOption(indicator.kind)?.pane === "own";
        if (indicator.state !== "AVAILABLE") continue;
        if (own) pane += 1;
        const precision = axisPrecision(indicator.lines.flatMap((line) => line.values));
        // The histogram goes first so the lines are drawn over it.
        for (const line of [...indicator.lines].sort((a, b) => Number(b.name === "histogram") - Number(a.name === "histogram"))) {
          const style = LINE_STYLE[`${indicator.kind}.${line.name}`];
          const color = token(style.color, "#8394a8");
          const common = {
            color, priceLineVisible: false, lastValueVisible: false, priceFormat: { type: "price" as const, precision, minMove: 10 ** -precision },
            // RSI is a 0 to 100 scale by definition; no threshold is drawn, because none is claimed.
            ...(indicator.kind === "rsi" ? { autoscaleInfoProvider: () => ({ priceRange: { minValue: 0, maxValue: 100 } }) } : {}),
          };
          const target = line.name === "histogram"
            ? chart.addSeries(HistogramSeries, common, own ? pane : 0)
            : chart.addSeries(LineSeries, { ...common, lineWidth: style.width, lineStyle: style.dash, crosshairMarkerVisible: false }, own ? pane : 0);
          // The library joins a line across empty slots, and a point's colour paints the segment that leaves it.
          const leaves = segmentLeavesPoint(line.values, points.map((point) => point.open_at), stepSeconds);
          target.setData(line.values.map((value, index): LineData<Time> | WhitespaceData<Time> => {
            const time = seconds(points[index].open_at);
            if (value === null) return { time };
            return { time, value: Number(value), ...(leaves[index] || line.name === "histogram" ? {} : { color: "transparent" }) };
          }));
          if (own) target.priceScale().applyOptions({ scaleMargins: { top: 0.16, bottom: 0.08 } });
          drawn.push({ series: target, color: style.color });
        }
        if (own) {
          const label = (color: string) => ({ horzAlign: "left" as const, vertAlign: "top" as const, lines: [{ text: indicatorTitle(indicator), color, fontSize: 11 }] });
          const watermark = createTextWatermark(chart.panes()[pane], label(colors.text));
          relabel.push((color) => watermark.applyOptions(label(color)));
        }
      }
      if (pane > 0) chart.panes().forEach((item, index) => item.setStretchFactor(index === 0 ? 3 : 1));
      chart.timeScale().fitContent();
      chart.subscribeCrosshairMove((param) => {
        const time = param.time === undefined ? null : (param.time as number);
        setHovered(time === null ? null : { time, index: byTime.get(time as UTCTimestamp) ?? null });
      });
      function retheme() {
        const next = palette();
        chart.applyOptions({
          layout: { textColor: next.text },
          grid: { vertLines: { color: next.grid }, horzLines: { color: next.grid } },
          timeScale: { borderColor: next.border },
          rightPriceScale: { borderColor: next.border },
        });
        series.applyOptions({ upColor: next.up, downColor: next.down, wickUpColor: next.up, wickDownColor: next.down });
        for (const apply of relabel) apply(next.text);
        for (const item of drawn) item.series.applyOptions({ color: token(item.color, "#8394a8") });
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
  }, [points, stepSeconds, byTime, annotations, indicators]);

  useEffect(() => {
    const onChange = () => setFullscreen(document.fullscreenElement === figure.current);
    document.addEventListener("fullscreenchange", onChange);
    return () => document.removeEventListener("fullscreenchange", onChange);
  }, []);

  function zoom(factor: number) {
    const scale = chartRef.current?.timeScale();
    const range = scale?.getVisibleLogicalRange();
    if (!scale || !range) return;
    const middle = (range.from + range.to) / 2;
    const half = Math.max(5, ((range.to - range.from) / 2) * factor);
    scale.setVisibleLogicalRange({ from: middle - half, to: middle + half });
  }

  function toggleFullscreen() {
    if (document.fullscreenElement) void document.exitFullscreen();
    else void figure.current?.requestFullscreen?.();
  }

  if (points.length === 0) return <p className="empty-notice">No candles in this view.</p>;
  const shown = hovered === null ? points[points.length - 1] : hovered.index === null ? null : points[hovered.index];
  const shownIndex = hovered === null ? points.length - 1 : hovered.index;
  const ownPanes = indicators.filter((item) => item.state === "AVAILABLE" && indicatorOption(item.kind)?.pane === "own").length;
  const rising = shown ? Number(shown.close) >= Number(shown.open) : true;

  return (
    <figure ref={figure} className={cn("market-chart ui m-0 flex min-w-0 flex-col rounded-md border border-line-subtle bg-surface-inset", fullscreen && "h-full p-3")}>
      <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-line-subtle px-3 py-1.5">
        <div className="market-chart-legend num flex min-w-0 flex-wrap items-center gap-x-3 gap-y-0.5 font-mono text-2xs text-fg-subtle" aria-live="off">
          {shown === null ? (
            <span className="market-chart-legend-time">
              {utcLabel(hovered?.time ?? 0)} <span className="market-chart-partial font-semibold text-warning-fg">NO SOURCE BAR (gap, not filled)</span>
            </span>
          ) : (
            <>
              <span className="market-chart-legend-time text-fg-muted">
                <span className="sr-only">{hovered === null ? "Last candle in view" : "Crosshair"}: </span>
                {utcLabel(seconds(shown.open_at))}
                {shown.close_at ? <span className="hidden md:inline"> → {utcLabel(seconds(shown.close_at))}</span> : ""}
              </span>
              <span>O <strong className={cn("font-semibold", rising ? "text-positive-fg" : "text-negative-fg")}>{decimalText(shown.open)}</strong></span>
              <span>H <strong className={cn("font-semibold", rising ? "text-positive-fg" : "text-negative-fg")}>{decimalText(shown.high)}</strong></span>
              <span>L <strong className={cn("font-semibold", rising ? "text-positive-fg" : "text-negative-fg")}>{decimalText(shown.low)}</strong></span>
              <span>C <strong className={cn("font-semibold", rising ? "text-positive-fg" : "text-negative-fg")}>{decimalText(shown.close)}</strong></span>
              <span>Vol <strong className="font-semibold text-fg">{decimalText(shown.volume)}</strong></span>
              <span>
                Bars {shown.bar_count}
                {shown.expected_bar_count !== null ? ` of ${shown.expected_bar_count}` : ""}
              </span>
              {shown.complete === false && <span className="market-chart-partial font-semibold text-warning-fg">PARTIAL CANDLE</span>}
            </>
          )}
        </div>
        <div role="toolbar" aria-label="Chart view" className="market-chart-controls flex items-center gap-0.5">
          <button type="button" className={TOOL} onClick={() => zoom(0.5)} aria-label="Zoom in" title="Zoom in"><ZoomIn aria-hidden="true" /></button>
          <button type="button" className={TOOL} onClick={() => zoom(2)} aria-label="Zoom out" title="Zoom out"><ZoomOut aria-hidden="true" /></button>
          <button type="button" className={TOOL} onClick={() => chartRef.current?.timeScale().fitContent()} title="Fit all candles in view">
            <Scan aria-hidden="true" />Fit all
          </button>
          <button type="button" className={TOOL} onClick={() => chartRef.current?.timeScale().scrollToRealTime()} title="Scroll to the last recorded candle (not a live price)">
            <MoveRight aria-hidden="true" />Last candle
          </button>
          <button type="button" className={TOOL} onClick={toggleFullscreen} aria-pressed={fullscreen} title={fullscreen ? "Exit full screen" : "Full screen"}>
            {fullscreen ? <Minimize2 aria-hidden="true" /> : <Maximize2 aria-hidden="true" />}
            <span className="hidden sm:inline">{fullscreen ? "Exit full screen" : "Full screen"}</span>
            <span className="sr-only sm:hidden">{fullscreen ? "Exit full screen" : "Full screen"}</span>
          </button>
        </div>
      </div>
      {indicators.length > 0 ? (
        <dl aria-label="Indicator values at the inspected candle" data-testid="indicator-legend"
          className="num ui m-0 flex flex-wrap gap-x-4 gap-y-1 border-b border-line-subtle px-3 py-1.5 font-mono text-2xs text-fg-subtle">
          {indicators.map((indicator) => (
            <div key={indicator.key} data-indicator={indicator.kind} className="flex flex-wrap items-center gap-x-2">
              <dt className="font-semibold text-fg-muted">{indicatorTitle(indicator)}</dt>
              {indicator.lines.map((line) => {
                const value = shownIndex === null ? null : line.values[shownIndex];
                const reason = shownIndex === null ? "no candle here" : lineReasonAt(line, points[shownIndex].open_at);
                const style = LINE_STYLE[`${indicator.kind}.${line.name}`];
                return (
                  <dd key={line.name} data-line={line.name} className="m-0 inline-flex items-center gap-1">
                    <span aria-hidden="true" className={cn("inline-block w-3 rounded-full", style.width === 1 ? "h-px" : "h-0.5", line.name === "histogram" && "h-2 rounded-none", style.swatch)} />
                    {indicator.lines.length > 1 ? <span>{line.name}</span> : null}
                    {value === null
                      ? <span className="text-warning-fg" title={reason ?? undefined}>n/a<span className="font-sans"> ({reason})</span></span>
                      : <strong className="font-semibold text-fg" title={`Exact: ${value}`}>{(indicator.kind === "rsi" ? formatRatio(value) : formatPrice(value)) ?? value}</strong>}
                  </dd>
                );
              })}
            </div>
          ))}
        </dl>
      ) : null}
      <div
        ref={container}
        className={cn("market-chart-canvas relative w-full [&_table]:m-0", fullscreen ? "min-h-0 flex-1" : CANVAS_HEIGHT[ownPanes])}
        role="img"
        aria-label={title}
        aria-busy={!ready}
      />
      {indicators.length > 0 ? (
        <div className="flex flex-wrap items-center gap-3 border-t border-line-subtle px-3 py-2 text-2xs text-fg-subtle">
          <label htmlFor="chart-candle-slider" className="font-medium text-fg-muted">Inspect candle</label>
          <input id="chart-candle-slider" type="range" min={0} max={points.length - 1} step={1} value={shownIndex ?? points.length - 1} className="min-w-40 flex-1"
            onChange={(event) => { const index = Number(event.target.value); setHovered({ time: seconds(points[index].open_at), index }); }}
            aria-valuetext={shownIndex === null ? "No candle" : `${utcLabel(seconds(points[shownIndex].open_at))}: ${indicators.map((item) => `${indicatorTitle(item)} ${item.lines.map((line) => `${item.lines.length > 1 ? `${line.name} ` : ""}${line.values[shownIndex] === null ? "unavailable" : formatPrice(line.values[shownIndex])}`).join(", ")}`).join("; ")}`} />
        </div>
      ) : null}
      <figcaption className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-t border-line-subtle px-3 py-1.5 text-2xs text-fg-subtle">
        <span className="market-chart-hint">Drag to pan, scroll or pinch to zoom, hover to inspect. All times UTC.</span>
        {/* The library's NOTICE attribution (Apache-2.0 §4(d)) and the required link, since attributionLogo is off. */}
        <span className="market-chart-hint">
          TradingView Lightweight Charts™ Copyright (c) 2025 TradingView, Inc.{" "}
          <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">https://www.tradingview.com/</a>
        </span>
      </figcaption>
    </figure>
  );
}

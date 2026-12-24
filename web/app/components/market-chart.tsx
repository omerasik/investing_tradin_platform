"use client";

import React, { useEffect, useId, useMemo, useRef, useState } from "react";
import type { CandlestickData, HistogramData, IChartApi, ISeriesApi, LineData, SeriesMarker, Time, UTCTimestamp, WhitespaceData } from "lightweight-charts";
import { History, Maximize2, Minimize2, MoveRight, Pause, PencilLine, Play, Scan, StepBack, StepForward, X, ZoomIn, ZoomOut } from "lucide-react";
import { drawingsUpTo, drawnPrice, type Drawing, type DrawingPoint } from "../lib/chart-drawings";
import { REPLAY_SPEEDS, replayStart, replayStep, upTo } from "../lib/chart-replay";
import { decimalText } from "../lib/decimal-text";
import { attachDrawings, type DrawingLayer } from "./chart-drawing-layer";
import { DrawingBar, useDrawings } from "./chart-drawings";
import { cn } from "../lib/cn";
import { formatPrice, formatRatio, readableTimestamp } from "../lib/format-decimal";
import { indicatorOption, indicatorTitle, lineReasonAt, segmentLeavesPoint, type Indicator } from "../lib/chart-indicators";
import { onThemeChange, themeColor, themeFont, withAlpha } from "../lib/theme-colors";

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
  /** Whether the recorded action buys or sells: a short is opened by selling and closed by buying. */
  side: "BUY" | "SELL";
  /** Legend text: the recorded price exactly as the ledger states it. */
  text: string;
};

/** Every candle in view, with room on the left so the first time label is not cut. */
function fitAll(chart: IChartApi, slots: number) {
  chart.timeScale().setVisibleLogicalRange({ from: -Math.max(1, slots * 0.02), to: slots + Math.max(1, slots * 0.03) });
}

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

function palette() {
  return {
    up: themeColor("--up", "#3fb984"),
    down: themeColor("--down", "#ef6a70"),
    partial: themeColor("--warning", "#f59e0b"),
    text: themeColor("--fg-subtle", "#8394a8"),
    grid: themeColor("--line-subtle", "#1c2733"),
    border: themeColor("--line", "#263342"),
    crosshair: themeColor("--fg-subtle", "#8394a8"),
  };
}

/** "7 May 2026, 05:00 UTC" for a reader; the exact instant stays in the tooltip. */
const withTime = (iso: string) => readableTimestamp(iso)?.text ?? iso;
const dayOnly = (iso: string) => withTime(iso).split(",")[0];
const dayLabel = (time: number) => new Date(time * 1000).toISOString().slice(0, 10);

const TOOL = "ui inline-flex size-8 cursor-pointer items-center justify-center rounded-md border border-transparent bg-transparent p-0 text-fg-muted hover:bg-surface-2 hover:text-fg [&_svg]:size-4";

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
  replayable = false,
  compact = false,
  drawingSeries,
  daily = false,
}: {
  points: MarketChartPoint[];
  /** Server-calculated lines, one value or one reason per point (already checked against these points). */
  indicators?: Indicator[];
  annotations?: MarketChartMarker[];
  /** The candle width in seconds; ``null`` for count-based buckets (gaps then cannot be drawn). */
  stepSeconds: number | null;
  title: string;
  /** Offers to hide the later candles and reveal them one by one. */
  replayable?: boolean;
  /** A lower chart, for a page with several of them. */
  compact?: boolean;
  /** Offers to draw lines, kept in this browser under this name. */
  drawingSeries?: string;
  /** One candle is one trading day of an exchange: days are shown without a time, and nights and weekends are no gaps. */
  daily?: boolean;
}) {
  const readable = daily ? dayOnly : withTime;
  const label = daily ? dayLabel : utcLabel;
  const figure = useRef<HTMLElement>(null);
  const sliderId = useId();
  const container = useRef<HTMLDivElement>(null);
  const chartRef = useRef<IChartApi | null>(null);
  const slotsRef = useRef(0);
  /** Draws everything up to a time, or all of it. Set once the chart exists. */
  const drawRef = useRef<((cutoff: number | null) => void) | null>(null);
  const cutoffRef = useRef<number | null>(null);
  const [hovered, setHovered] = useState<{ time: number; index: number | null } | null>(null);
  const [ready, setReady] = useState(false);
  const [fullscreen, setFullscreen] = useState(false);
  /** The last candle a replay shows, or null when all are shown. */
  const [replay, setReplay] = useState<number | null>(null);
  const [playing, setPlaying] = useState(false);
  const [speed, setSpeed] = useState<number>(2);
  const replayButton = useRef<HTMLButtonElement>(null);
  const drawing = useDrawings(drawingSeries);
  const layerRef = useRef<DrawingLayer | null>(null);
  const timesRef = useRef<readonly number[]>([]);
  const linesRef = useRef<Drawing[]>([]);
  /** Takes a clicked spot while a line is being drawn. */
  const placeRef = useRef<((point: DrawingPoint) => void) | null>(null);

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
          background: { color: "transparent" }, textColor: colors.text, fontFamily: themeFont(), fontSize: 11,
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
        localization: { timeFormatter: (time: Time) => label(time as number) },
        timeScale: { timeVisible: !daily && (stepSeconds === null || stepSeconds < 86_400), secondsVisible: false, borderColor: colors.border, rightOffset: 4 },
        rightPriceScale: { borderColor: colors.border, scaleMargins: { top: 0.08, bottom: 0.24 } },
      });
      chartRef.current = chart;
      const priceDecimals = axisPrecision(points.map((point) => point.high));
      const series = chart.addSeries(CandlestickSeries, {
        upColor: colors.up, downColor: colors.down, wickUpColor: colors.up, wickDownColor: colors.down, borderVisible: false,
        // Axis decimals follow the size of the prices, so a coin below one unit is not rounded to cents.
        priceFormat: { type: "price", precision: priceDecimals, minMove: 10 ** -priceDecimals },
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
        markers.push(annotation.side === "BUY"
          ? { time, position: "belowBar", shape: "arrowUp", color: colors.up, text: annotation.text }
          : { time, position: "aboveBar", shape: "arrowDown", color: colors.down, text: annotation.text });
      }
      markers.sort((a, b) => (a.time as number) - (b.time as number));
      const marks = markers.length > 0 ? createSeriesMarkers(series, []) : null;
      const layers: ((cutoff: number | null) => void)[] = [];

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
          const color = themeColor(style.color, "#8394a8");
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
          const lineData = line.values.map((value, index): LineData<Time> | WhitespaceData<Time> => {
            const time = seconds(points[index].open_at);
            if (value === null) return { time };
            return { time, value: Number(value), ...(leaves[index] || line.name === "histogram" ? {} : { color: "transparent" }) };
          });
          layers.push((cutoff) => target.setData(upTo(lineData, cutoff)));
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
      const layer = attachDrawings(chart, series, stepSeconds, themeColor("--accent", "#3aa0c4"));
      layerRef.current = layer;
      const draw = (cutoff: number | null) => {
        const shownData = upTo(data, cutoff);
        series.setData(shownData);
        volume.setData(upTo(volumes, cutoff));
        marks?.setMarkers(upTo(markers, cutoff));
        for (const set of layers) set(cutoff);
        slotsRef.current = shownData.length;
        timesRef.current = shownData.map((item) => item.time as number);
        layer.show(linesRef.current, timesRef.current);
        element.dataset.drawnUntil = String(shownData.at(-1)?.time ?? "");
      };
      draw(cutoffRef.current);
      drawRef.current = draw;
      fitAll(chart, slotsRef.current);
      chart.subscribeCrosshairMove((param) => {
        const time = param.time === undefined ? null : (param.time as number);
        setHovered(time === null ? null : { time, index: byTime.get(time as UTCTimestamp) ?? null });
      });
      // Read from the pointer itself: the library drops a second click that follows within half a second.
      let pressed: { x: number; y: number } | null = null;
      const press = (event: PointerEvent) => { pressed = event.isPrimary && event.button === 0 ? { x: event.clientX, y: event.clientY } : null; };
      const release = (event: PointerEvent) => {
        const still = pressed !== null && Math.hypot(event.clientX - pressed.x, event.clientY - pressed.y) < 5;
        pressed = null;
        const box = element.getBoundingClientRect(); const x = event.clientX - box.left; const y = event.clientY - box.top;
        const times = timesRef.current;
        // Only a click into the price pane is a price: not a drag, the price axis or an indicator below.
        if (!placeRef.current || !still || times.length === 0 || x >= chart.timeScale().width() || y >= chart.panes()[0].getHeight()) return;
        const logical = chart.timeScale().coordinateToLogical(x);
        const price = drawnPrice(series.coordinateToPrice(y), priceDecimals);
        if (logical === null || price === null) return;
        placeRef.current({ time: times[Math.max(0, Math.min(Math.round(logical), times.length - 1))], price });
      };
      element.addEventListener("pointerdown", press);
      element.addEventListener("pointerup", release);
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
        layer.color(themeColor("--accent", "#3aa0c4"));
        for (const item of drawn) item.series.applyOptions({ color: themeColor(item.color, "#8394a8") });
      }
      const stopTheme = onThemeChange(retheme);
      setReady(true);
      cleanup = () => {
        stopTheme();
        chartRef.current = null;
        drawRef.current = null;
        layerRef.current = null;
        element.removeEventListener("pointerdown", press);
        element.removeEventListener("pointerup", release);
        chart.remove();
      };
    });
    return () => {
      disposed = true;
      cleanup?.();
    };
  }, [points, stepSeconds, byTime, annotations, indicators, daily, label]);

  const cutoff = replay === null ? null : seconds(points[Math.min(replay, points.length - 1)].open_at);
  useEffect(() => {
    cutoffRef.current = cutoff;
    drawRef.current?.(cutoff);
  }, [cutoff]);

  const lines = useMemo(() => drawingsUpTo(drawing.drawings, cutoff), [drawing.drawings, cutoff]);
  useEffect(() => {
    linesRef.current = lines;
    layerRef.current?.show(lines, timesRef.current);
  }, [lines]);
  useEffect(() => { placeRef.current = drawing.tool ? drawing.place : null; });

  const atEnd = replay !== null && replay >= points.length - 1;
  const running = playing && replay !== null && !atEnd;
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => setReplay((position) => (position === null ? null : replayStep(position, 1, points.length))), 1000 / speed);
    return () => clearInterval(timer);
  }, [running, speed, points.length]);

  function moveReplay(position: number) {
    setPlaying(false);
    setHovered(null);
    setReplay(position);
  }

  function startReplay() {
    const position = replayStart(points.length, hovered?.index ?? null);
    moveReplay(position);
    // A close look at the newest shown candles; the view then follows them.
    requestAnimationFrame(() => chartRef.current?.timeScale().setVisibleLogicalRange({ from: slotsRef.current - 80, to: slotsRef.current + 8 }));
  }

  function endReplay() {
    setPlaying(false);
    setHovered(null);
    setReplay(null);
    requestAnimationFrame(() => {
      if (chartRef.current) fitAll(chartRef.current, slotsRef.current);
      replayButton.current?.focus();
    });
  }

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

  if (points.length === 0) return <p className="ui m-0 text-sm text-fg-muted">No candles in this view.</p>;
  const last = Math.min(replay ?? points.length - 1, points.length - 1);
  // While a replay runs, a candle under a resting pointer never shows a later one.
  const shownIndex = hovered === null ? last : hovered.index === null ? null : Math.min(hovered.index, last);
  const shown = shownIndex === null ? null : points[shownIndex];
  const ownPanes = indicators.filter((item) => item.state === "AVAILABLE" && indicatorOption(item.kind)?.pane === "own").length;
  const rising = shown ? Number(shown.close) >= Number(shown.open) : true;

  return (
    <figure ref={figure} className={cn("market-chart ui m-0 flex min-w-0 flex-col bg-surface", fullscreen && "h-full p-3")}>
      <div className="flex items-start justify-between gap-x-4 px-3 py-1.5 max-sm:flex-col">
        <div className="market-chart-legend num flex min-h-8 min-w-0 flex-wrap items-center gap-x-3 gap-y-0.5 text-sm text-fg-subtle" aria-live="off">
          {shown === null ? (
            <span className="text-fg-muted">
              {hovered ? readable(new Date(hovered.time * 1000).toISOString()) : null} <span className="font-medium text-warning-fg">No data was recorded here</span>
            </span>
          ) : (
            <>
              <span className="text-fg-muted" title={shown.close_at ? `${label(seconds(shown.open_at))} to ${label(seconds(shown.close_at))}` : label(seconds(shown.open_at))}>
                <span className="sr-only">{hovered === null ? (replay === null ? "Last candle in view" : "Newest candle of the replay") : "Candle under the pointer"}, opened </span>{readable(shown.open_at)}
              </span>
              <span>Open <span className="text-fg">{decimalText(shown.open)}</span></span>
              <span>High <span className="text-fg">{decimalText(shown.high)}</span></span>
              <span>Low <span className="text-fg">{decimalText(shown.low)}</span></span>
              <span>Close <strong className={cn("font-semibold", rising ? "text-up" : "text-down")}>{decimalText(shown.close)}</strong></span>
              <span>Volume <span className="text-fg">{decimalText(shown.volume)}</span></span>
              {shown.expected_bar_count === null ? <span>{shown.bar_count} bars</span> : null}
              {shown.complete === false ? <span className="font-medium text-warning-fg">Partial: {shown.bar_count} of {shown.expected_bar_count} bars recorded</span> : null}
            </>
          )}
        </div>
        <div role="toolbar" aria-label="Chart view" className="flex shrink-0 items-center max-sm:-ml-2">
          {replayable && replay === null && points.length > 1 ? (
            <button type="button" ref={replayButton} className={cn(TOOL, "w-auto gap-1.5 px-2 text-sm")} onClick={startReplay} title="Hide the later candles and reveal them one by one" data-testid="replay-start">
              <History aria-hidden="true" />Replay
            </button>
          ) : null}
          {drawingSeries ? (
            <button type="button" className={cn(TOOL, "w-auto gap-1.5 px-2 text-sm", drawing.open && "bg-surface-2 text-fg")} aria-expanded={drawing.open} onClick={() => drawing.setOpen(!drawing.open)} title="Draw price lines and trend lines" data-testid="draw-open">
              <PencilLine aria-hidden="true" />Draw
            </button>
          ) : null}
          <button type="button" className={TOOL} onClick={() => zoom(0.5)} aria-label="Zoom in" title="Zoom in"><ZoomIn aria-hidden="true" /></button>
          <button type="button" className={TOOL} onClick={() => zoom(2)} aria-label="Zoom out" title="Zoom out"><ZoomOut aria-hidden="true" /></button>
          <button type="button" className={TOOL} onClick={() => { if (chartRef.current) fitAll(chartRef.current, slotsRef.current); }} aria-label="Fit all candles in view" title="Fit all candles in view">
            <Scan aria-hidden="true" />
          </button>
          <button type="button" className={TOOL} onClick={() => chartRef.current?.timeScale().scrollToRealTime()} aria-label="Go to the last recorded candle" title="Go to the last recorded candle (not a live price)">
            <MoveRight aria-hidden="true" />
          </button>
          <button type="button" className={TOOL} onClick={toggleFullscreen} aria-label={fullscreen ? "Exit full screen" : "Full screen"} title={fullscreen ? "Exit full screen" : "Full screen"}>
            {fullscreen ? <Minimize2 aria-hidden="true" /> : <Maximize2 aria-hidden="true" />}
          </button>
        </div>
      </div>
      {indicators.length > 0 ? (
        <dl aria-label="Indicator values at the inspected candle" data-testid="indicator-legend"
          className="num ui m-0 flex flex-wrap gap-x-5 gap-y-1 px-3 pb-1.5 text-xs text-fg-subtle">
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
                      ? <span className="text-warning-fg" title={reason ?? undefined}>n/a<span> ({reason})</span></span>
                      : <strong className="font-semibold text-fg" title={`Exact: ${value}`}>{(indicator.kind === "rsi" ? formatRatio(value) : formatPrice(value)) ?? value}</strong>}
                  </dd>
                );
              })}
            </div>
          ))}
        </dl>
      ) : null}
      {replay !== null ? (
        <div role="toolbar" aria-label="Replay" data-testid="replay-bar" className="mx-3 mb-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 rounded-md bg-surface-2 px-2 py-1 text-sm">
          <button type="button" className={TOOL} onClick={() => moveReplay(replayStep(replay, -1, points.length))} aria-label="One candle back" title="One candle back"><StepBack aria-hidden="true" /></button>
          <button type="button" autoFocus className={cn(TOOL, "aria-disabled:opacity-50")} aria-disabled={atEnd} onClick={() => { setHovered(null); setPlaying(!running); }} aria-label={running ? "Pause" : "Play"} title={running ? "Pause" : "Play"} data-testid="replay-play">
            {running ? <Pause aria-hidden="true" /> : <Play aria-hidden="true" />}
          </button>
          <button type="button" className={TOOL} onClick={() => moveReplay(replayStep(replay, 1, points.length))} aria-label="One candle forward" title="One candle forward"><StepForward aria-hidden="true" /></button>
          <label className="ui flex items-center gap-1.5 text-xs text-fg-muted">Speed
            <select value={speed} onChange={(event) => setSpeed(Number(event.target.value))} className="ui h-8 rounded-md border border-line bg-surface px-2 text-sm text-fg">
              {REPLAY_SPEEDS.map((value) => <option key={value} value={value}>{value} per second</option>)}
            </select>
          </label>
          <span className="num min-w-0 text-fg-muted" data-testid="replay-count">{atEnd ? "All candles shown" : `Candle ${(replay + 1).toLocaleString("en-US")} of ${points.length.toLocaleString("en-US")}. Later ones are hidden.`}</span>
          <button type="button" className={cn(TOOL, "ml-auto w-auto gap-1.5 px-2 text-sm")} onClick={endReplay} data-testid="replay-end"><X aria-hidden="true" />End replay</button>
        </div>
      ) : null}
      {drawing.open ? <DrawingBar state={drawing} candle={shown ? { time: seconds(shown.open_at), price: shown.close } : null} /> : null}
      <div
        ref={container}
        className={cn("market-chart-canvas relative w-full [&_table]:m-0 [&_table]:bg-transparent [&_td]:bg-transparent [&_tr]:bg-transparent", fullscreen ? "min-h-0 flex-1" : compact ? "h-[clamp(260px,38vh,420px)]" : CANVAS_HEIGHT[ownPanes], drawing.tool && "cursor-crosshair")}
        role="img"
        aria-label={title}
        aria-busy={!ready}
      />
      <div className="flex items-center gap-3 px-3 py-1.5 text-xs text-fg-subtle">
        <label htmlFor={sliderId} className="ui shrink-0 text-fg-muted">{replay === null ? "Inspect candle" : "Show up to candle"}</label>
        <input id={sliderId} data-testid="chart-candle-slider" type="range" min={0} max={points.length - 1} step={1} value={replay ?? shownIndex ?? points.length - 1} className="ui h-6 min-w-0 flex-1 accent-accent-solid"
          onChange={(event) => { const index = Number(event.target.value); if (replay !== null) moveReplay(index); else setHovered({ time: seconds(points[index].open_at), index }); }}
          aria-valuetext={shownIndex === null ? "No candle" : [`${readable(points[shownIndex].open_at)}: close ${decimalText(points[shownIndex].close)}`,
            ...indicators.map((item) => `${indicatorTitle(item)} ${item.lines.map((line) => `${item.lines.length > 1 ? `${line.name} ` : ""}${line.values[shownIndex] === null ? "unavailable" : formatPrice(line.values[shownIndex])}`).join(", ")}`)].join("; ")} />
      </div>
      <figcaption className="flex flex-wrap items-center justify-between gap-x-4 gap-y-0.5 px-3 pb-2 text-2xs text-fg-subtle">
        <span>Drag to move, scroll or pinch to zoom. {daily ? "One candle is one trading day." : "All times UTC."}</span>
        {/* The library's NOTICE attribution (Apache-2.0 §4(d)) and the required link, since attributionLogo is off. */}
        <span>
          TradingView Lightweight Charts™ Copyright (c) 2025 TradingView, Inc.{" "}
          <a href="https://www.tradingview.com/" target="_blank" rel="noopener noreferrer">https://www.tradingview.com/</a>
        </span>
      </figcaption>
    </figure>
  );
}

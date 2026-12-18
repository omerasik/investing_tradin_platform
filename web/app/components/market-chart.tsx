"use client";

import React, { useEffect, useMemo, useRef, useState } from "react";
import type { CandlestickData, HistogramData, IChartApi, SeriesMarker, Time, UTCTimestamp, WhitespaceData } from "lightweight-charts";
import { Maximize2, Minimize2, MoveRight, Scan, ZoomIn, ZoomOut } from "lucide-react";
import { decimalText } from "../lib/decimal-text";
import { cn } from "../lib/cn";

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
}: {
  points: MarketChartPoint[];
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
    import("lightweight-charts").then(({ CandlestickSeries, HistogramSeries, createChart, createSeriesMarkers }) => {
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
  }, [points, stepSeconds, byTime, annotations]);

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
      <div
        ref={container}
        className={cn("market-chart-canvas relative w-full", fullscreen ? "min-h-0 flex-1" : "h-[clamp(340px,56vh,620px)]")}
        role="img"
        aria-label={title}
        aria-busy={!ready}
      />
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

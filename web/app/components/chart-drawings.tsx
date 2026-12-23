"use client";

import React, { useCallback, useEffect, useMemo, useState, useSyncExternalStore } from "react";
import { Minus, TrendingUp, X } from "lucide-react";
import { drawingsKey, MAX_DRAWINGS, parseDrawings, trendLine, type Drawing, type DrawingPoint, type DrawingTool } from "../lib/chart-drawings";
import { cn } from "../lib/cn";
import { formatPrice, readableTimestamp } from "../lib/format-decimal";

const CHANGED = "chart-drawings-changed";

function subscribe(onChange: () => void) {
  window.addEventListener("storage", onChange);
  window.addEventListener(CHANGED, onChange);
  return () => { window.removeEventListener("storage", onChange); window.removeEventListener(CHANGED, onChange); };
}

/** The reader's lines for one series, kept in this browser, and the line being drawn. */
export function useDrawings(series: string | undefined) {
  const read = useCallback(() => { try { return series ? window.localStorage.getItem(drawingsKey(series)) : null; } catch { return null; } }, [series]);
  const stored = useSyncExternalStore(subscribe, read, () => null);
  const drawings = useMemo(() => parseDrawings(stored), [stored]);
  const [open, setOpen] = useState(false);
  const [tool, setTool] = useState<DrawingTool | null>(null);
  const [start, setStart] = useState<DrawingPoint | null>(null);
  const [notice, setNotice] = useState<string | null>(null);

  function save(next: Drawing[]) {
    if (!series) return;
    try {
      if (next.length) window.localStorage.setItem(drawingsKey(series), JSON.stringify(next));
      else window.localStorage.removeItem(drawingsKey(series));
      setNotice(null);
    } catch { setNotice("Not saved: this browser does not allow the page to keep data."); }
    window.dispatchEvent(new Event(CHANGED));
  }
  function choose(next: DrawingTool | null) { setTool(next); setStart(null); setNotice(null); }
  // A click on the chart takes the focus away from the bar, so Escape is heard on the whole page.
  useEffect(() => {
    if (!tool) return;
    const cancel = (event: KeyboardEvent) => { if (event.key === "Escape") { setTool(null); setStart(null); setNotice(null); } };
    window.addEventListener("keydown", cancel);
    return () => window.removeEventListener("keydown", cancel);
  }, [tool]);
  /** One chosen spot on the chart: a horizontal line needs one, a trend line two. */
  function place(point: DrawingPoint) {
    if (!tool) return;
    if (tool === "TREND" && !start) { setStart(point); setNotice(null); return; }
    const id = globalThis.crypto.randomUUID();
    const drawing: Drawing | null = tool === "LEVEL" ? { id, kind: "LEVEL", price: point.price } : trendLine(id, start!, point);
    if (!drawing) { setNotice("Choose a second point on another candle."); return; }
    choose(null);
    save([...drawings, drawing]);
  }
  return { drawings, open, tool, start, notice, choose, place, remove: (id: string) => save(drawings.filter((item) => item.id !== id)),
    setOpen: (next: boolean) => { setOpen(next); choose(null); } };
}

const BUTTON = "ui inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border px-2 text-sm [&_svg]:size-4 disabled:cursor-not-allowed disabled:opacity-50";
const when = (time: number) => readableTimestamp(new Date(time * 1000).toISOString())?.text ?? "";
const price = (text: string) => formatPrice(text) ?? text;
const describe = (item: Drawing) => (item.kind === "LEVEL" ? `Price line at ${price(item.price)}`
  : `Trend line from ${price(item.from.price)}, ${when(item.from.time)}, to ${price(item.to.price)}, ${when(item.to.time)}`);

/** The bar with the drawing tools. Every step can also be done with the keyboard, through the inspected candle. */
export function DrawingBar({ state, candle }: { state: ReturnType<typeof useDrawings>; candle: DrawingPoint | null }) {
  const { drawings, tool, start, notice } = state;
  const full = drawings.length >= MAX_DRAWINGS;
  const hint = notice ?? (tool === "LEVEL" ? "Click the price where the line belongs."
    : tool === "TREND" ? (start ? `First point: ${price(start.price)}. Click the second one.` : "Click the first point.")
      : full ? `The limit of ${MAX_DRAWINGS} lines is reached. Remove one to draw another.` : drawings.length ? "Your lines are kept in this browser only." : "Choose a line, then click the chart. Lines are kept in this browser only.");
  return (
    <div data-testid="drawing-bar" className="mx-3 mb-1.5 rounded-md bg-surface-2 px-2 py-1 text-sm">
      <div role="toolbar" aria-label="Drawing" className="flex flex-wrap items-center gap-x-2 gap-y-1">
        {([["LEVEL", "Price line", Minus], ["TREND", "Trend line", TrendingUp]] as const).map(([kind, label, Icon]) => (
          <button key={kind} type="button" disabled={full} aria-pressed={tool === kind} onClick={() => state.choose(tool === kind ? null : kind)} data-testid={`draw-${kind.toLowerCase()}`}
            className={cn(BUTTON, tool === kind ? "border-accent bg-accent-soft text-fg" : "border-line bg-surface text-fg-muted hover:text-fg")}><Icon aria-hidden="true" />{label}</button>
        ))}
        {tool ? <button type="button" disabled={!candle} onClick={() => candle && state.place(candle)} data-testid="draw-candle" className={cn(BUTTON, "border-line bg-surface text-fg-muted hover:text-fg")}
          title="Uses the closing price of the candle shown above the chart. The slider below the chart changes it.">Use the shown candle&apos;s close</button> : null}
        <span role="status" className="min-w-0 text-fg-muted" data-testid="draw-hint">{hint}</span>
        <button type="button" onClick={() => state.setOpen(false)} data-testid="draw-done" className={cn(BUTTON, "ml-auto border-transparent bg-transparent text-fg-muted hover:text-fg")}>Done</button>
      </div>
      {drawings.length ? (
        <ul aria-label="Your lines" className="ui m-0 mt-1 flex max-h-28 list-none flex-wrap gap-1.5 overflow-y-auto p-0 pb-1">
          {drawings.map((item) => (
            <li key={item.id} className="inline-flex min-w-0 items-center gap-1 rounded-md border border-line bg-surface pl-2 text-xs text-fg">
              <span className="num min-w-0 py-1">{describe(item)}</span>
              <button type="button" onClick={() => state.remove(item.id)} aria-label={`Remove: ${describe(item)}`} title="Remove"
                className="ui inline-flex size-7 shrink-0 cursor-pointer items-center justify-center rounded-md border-0 bg-transparent p-0 text-fg-muted hover:text-fg [&_svg]:size-3.5"><X aria-hidden="true" /></button>
            </li>
          ))}
        </ul>
      ) : null}
    </div>
  );
}

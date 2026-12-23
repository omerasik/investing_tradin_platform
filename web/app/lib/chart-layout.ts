/** Several charts on one page. The choice lives in the address, so it can be bookmarked and shared. */
export type ChartPanel = { series: string; timeframe: string };
export const MAX_PANELS = 4;
const PANEL = /^([0-9a-f]{64})\.(1m|1h|4h|1d)$/;

/** The charts an address asks for, in order. What is not a chart, a repeat or beyond the limit is left out and counted. */
export function parseLayout(value: string | string[] | undefined): { panels: ChartPanel[]; dropped: number } {
  const texts = value === undefined ? [] : Array.isArray(value) ? value : [value];
  const panels: ChartPanel[] = [];
  for (const text of new Set(texts)) {
    const match = PANEL.exec(text);
    if (match && panels.length < MAX_PANELS) panels.push({ series: match[1], timeframe: match[2] });
  }
  return { panels, dropped: texts.length - panels.length };
}

/** The address of these charts. A repeated chart is named once. */
export function layoutHref(panels: readonly ChartPanel[]): string {
  const names = [...new Set(panels.map((panel) => `${panel.series}.${panel.timeframe}`))];
  return names.length ? `/chart/compare?${names.map((name) => `c=${name}`).join("&")}` : "/chart/compare";
}

/** The candle length for a further chart of a series: one that is not on the page yet, the preferred one first. */
export function freeTimeframe(series: string, served: readonly string[], panels: readonly ChartPanel[], preferred: string): string | null {
  const used = new Set(panels.filter((panel) => panel.series === series).map((panel) => panel.timeframe));
  const free = served.filter((id) => !used.has(id));
  return free.includes(preferred) ? preferred : free.at(-1) ?? null;
}

/** One chart replaced by another. If that one is on the page already, the two change places, so none is lost. */
export function replacePanel(panels: readonly ChartPanel[], index: number, next: ChartPanel): ChartPanel[] {
  const same = (panel: ChartPanel) => panel.series === next.series && panel.timeframe === next.timeframe;
  return panels.map((panel, i) => (i === index ? next : same(panel) ? panels[index] : panel));
}

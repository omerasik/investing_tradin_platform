import React from "react";
import Link from "next/link";
import { ChevronDown, SlidersHorizontal } from "lucide-react";
import { OriginBadge } from "../browse";
import { Popover } from "../ui/popover";
import { IndicatorForm } from "../chart-indicators";
import type { IndicatorSelection } from "../../lib/chart-indicators";
import { cn } from "../../lib/cn";
import type { SeriesRow } from "./series-table";

const CONTROL = "inline-flex h-8 cursor-pointer items-center gap-1.5 rounded-md border border-line bg-surface px-2.5 text-sm font-medium text-fg hover:border-line-strong";
// The row is the positioning context, so a panel can use the full width of a phone.
const PANEL = "absolute inset-x-3 top-full z-20 mt-1 max-h-[70vh] overflow-y-auto rounded-lg border border-line bg-surface shadow-pop sm:right-auto";

/** What is charted and how: series, candle length and indicators, in one row above the chart. */
export function ChartControls({ rows, selected, timeframes, timeframe, timeframeHref, indicators }: {
  rows: SeriesRow[]; selected?: SeriesRow; timeframes: readonly { id: string; served: boolean }[]; timeframe?: string;
  timeframeHref: (timeframe: string) => string; indicators?: { href: string; selection: IndicatorSelection };
}) {
  const count = indicators?.selection.selected.length ?? 0;
  return (
    <div className="relative flex flex-wrap items-center gap-2 border-b border-line-subtle px-3 py-2">
      {rows.length > 0 ? (
        <Popover aria-label="Series" summaryClassName={cn(CONTROL, "max-w-[min(20rem,calc(100vw-4rem))]")} panelClassName={cn(PANEL, "p-1 sm:w-[400px]")}
          summary={<><span className="truncate">{selected ? selected.name : "Choose a series"}</span><ChevronDown aria-hidden="true" className="size-3.5 shrink-0 text-fg-subtle" /></>}>
          <ul className="ui m-0 list-none p-0">
            {rows.map((row) => (
              <li key={row.key}>
                <Link href={row.href} aria-current={row.key === selected?.key ? "true" : undefined}
                  className={cn("flex items-center justify-between gap-3 rounded-md px-2.5 py-2 text-sm no-underline hover:bg-surface-2", row.key === selected?.key && "bg-accent-soft")}>
                  <span className="min-w-0">
                    <span className="block truncate font-medium text-fg">{row.name}</span>
                    <span className="block truncate text-xs text-fg-subtle">{row.source}</span>
                  </span>
                  <OriginBadge classification={row.classification} syntheticFlag={row.syntheticFlag} />
                </Link>
              </li>
            ))}
          </ul>
        </Popover>
      ) : null}

      {selected && timeframe ? (
        <nav aria-label="Timeframe">
          <ul className="ui m-0 flex list-none items-center gap-0.5 rounded-md bg-surface-2 p-0.5">
            {timeframes.map(({ id, served }) => (
              <li key={id}>
                {served ? (
                  <Link href={timeframeHref(id)} aria-current={id === timeframe ? "page" : undefined}
                    className={cn("inline-flex h-7 min-w-9 items-center justify-center rounded-[5px] px-2 text-sm font-medium no-underline",
                      id === timeframe ? "bg-surface text-fg shadow-sm" : "text-fg-muted hover:text-fg")}>{id}</Link>
                ) : (
                  <span title={`This series has no ${id} candles`} className="inline-flex h-7 min-w-9 items-center justify-center px-2 text-sm text-fg-subtle line-through">
                    {id}<span className="sr-only"> is not available for this series</span>
                  </span>
                )}
              </li>
            ))}
          </ul>
        </nav>
      ) : null}

      {indicators ? (
        <Popover data-testid="indicator-controls" summaryClassName={CONTROL} panelClassName={cn(PANEL, "sm:w-[620px]")}
          summary={<>
            <SlidersHorizontal aria-hidden="true" className="size-3.5 text-fg-subtle" />Indicators
            {count ? <span className="num rounded-full bg-accent-soft px-1.5 text-xs text-accent-fg">{count}<span className="sr-only"> selected</span></span> : null}
          </>}>
          <IndicatorForm href={indicators.href} selection={indicators.selection} />
        </Popover>
      ) : null}
    </div>
  );
}

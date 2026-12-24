"use client";

import React, { useMemo, useState } from "react";
import type { EvidenceResult } from "../../operator-contracts";
import { cn } from "../../lib/cn";
import { formatPercent, formatPrice, readableTimestamp, signOf } from "../../lib/format-decimal";
import { noChartText, RANGE_NAME, splitText, type SharePriceChart } from "../../lib/share-price-chart";
import { MarketChart, type MarketChartPoint } from "../market-chart";
import { Panel, StateNotice } from "../ui/panel";

const dayText = (day: string) => readableTimestamp(`${day}T00:00:00Z`)?.text.split(",")[0] ?? day;

/** The recorded daily prices above the company's figures. Every number comes from the server; the buttons only choose the days. */
export function SharePricePanel({ result }: { result: EvidenceResult<SharePriceChart> }) {
  const chart = result.state === "AVAILABLE" ? result.value : null;
  if (chart?.state !== "AVAILABLE") {
    return (
      <StateNotice title="No price chart" className="mb-4" role="note">
        <p className="m-0" data-testid="share-price-reason" data-reason={chart?.reason ?? result.state}>{chart ? noChartText(chart.reason ?? "") : "The recorded prices could not be loaded. Reload the page to try again."}</p>
      </StateNotice>
    );
  }
  return <Prices chart={chart} />;
}

function Prices({ chart }: { chart: SharePriceChart }) {
  const [name, setName] = useState(chart.ranges.some((range) => range.name === "1Y") ? "1Y" : "ALL");
  const range = chart.ranges.find((item) => item.name === name) ?? chart.ranges[chart.ranges.length - 1];
  const points = useMemo<MarketChartPoint[]>(() => chart.bars.filter((bar) => bar.day >= range.start).map((bar) => ({
    open_at: `${bar.day}T00:00:00Z`, close_at: null, open: bar.open, high: bar.high, low: bar.low, close: bar.close, volume: bar.volume,
    bar_count: 1, expected_bar_count: 1, complete: true,
  })), [chart.bars, range.start]);
  const newest = chart.bars[chart.bars.length - 1];
  const splits = chart.splits.filter((split) => split.day > range.start);
  const missing = chart.missing.filter((day) => day > range.start);
  const sign = signOf(range.change);
  return (
    <Panel id="price" title="Price" className="mb-5" bodyClassName="p-0" data-testid="share-price-panel"
      description={`Daily prices recorded from ${chart.provider}${chart.invented ? " (invented)" : ""}. Not a live price.`}
      actions={
        <div role="group" aria-label="Time range" className="inline-flex overflow-hidden rounded-md border border-line bg-surface">
          {chart.ranges.map((item) => (
            <button key={item.name} type="button" aria-pressed={item.name === range.name} data-testid={`range-${item.name}`} onClick={() => setName(item.name)}
              className="ui inline-flex h-8 cursor-pointer items-center border-0 bg-transparent px-3 text-sm font-medium text-fg-muted hover:text-fg aria-pressed:bg-surface-2 aria-pressed:text-fg">{RANGE_NAME[item.name] ?? item.name}</button>
          ))}
        </div>
      }>
      <p className="ui m-0 flex flex-wrap items-baseline gap-x-3 gap-y-1 px-4 pt-3" data-testid="share-price-now">
        <span className="num text-xl font-semibold text-fg" title={`Exact: ${newest.close} ${chart.currency}`}>{formatPrice(newest.close)} {chart.currency}</span>
        <span className="text-sm text-fg-muted">Close of {dayText(newest.day)}</span>
        <span className="text-sm text-fg-muted"><strong className={cn("num font-semibold", sign === "positive" ? "text-up" : sign === "negative" ? "text-down" : "text-fg")} title={`Exact: ${range.change}`}>{formatPercent(range.change)}</strong> since {dayText(range.start)}</span>
      </p>
      <MarketChart daily compact stepSeconds={null} points={points} title={`Daily prices of ${chart.symbol} from ${dayText(range.start)} to ${dayText(newest.day)}`} />
      <ul className="ui m-0 flex list-disc flex-col gap-1 border-t border-line-subtle py-3 pl-8 pr-4 text-xs text-fg-muted" data-testid="share-price-notes">
        <li>Dividends are not included, so a holder received more than the change shows if any were paid.</li>
        {splits.map((split) => <li key={split.day}>Split {splitText(split.ratio)} on {dayText(split.day)}. Earlier prices are converted, so that the split is not shown as a price change.</li>)}
        {missing.length > 0 ? <li>No price is recorded for {missing.slice(0, 5).map(dayText).join(", ")}{missing.length > 5 ? ` and ${missing.length - 5} more trading days` : ""}. Nothing is filled in.</li> : null}
      </ul>
    </Panel>
  );
}

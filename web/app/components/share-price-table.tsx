import React from "react";
import Link from "next/link";
import { formatPrice, readableTimestamp } from "../lib/format-decimal";
import type { SharePriceRow } from "../lib/share-price-board";
import { Change } from "./ui/change";
import { Sparkline } from "./ui/sparkline";

const dayText = (day: string) => readableTimestamp(`${day}T00:00:00Z`)?.text.split(",")[0] ?? day;

/** Recorded closes, one row for each share or fund. Every number is the server's; a row leads to the chart of its company. */
export function SharePriceTable({ rows, label }: { rows: readonly SharePriceRow[]; label: string }) {
  return (
    <div className="table-scroll scroll-thin max-h-[26rem]" tabIndex={0} role="region" aria-label={label}>
      <table className="wt ui wt-pin" data-testid="share-price-table">
        <thead><tr>
          <th scope="col">Share or fund</th><th scope="col" className="r">Last close</th><th scope="col" className="r">1 day</th>
          <th scope="col" className="r">3 months</th><th scope="col" className="r">1 year</th><th scope="col">Trend</th><th scope="col">Close of</th>
        </tr></thead>
        <tbody>{rows.map((row) => (
          <tr key={row.instrument_id} data-symbol={row.symbol}>
            <th scope="row" className="whitespace-nowrap"><Link href={`/instruments/${encodeURIComponent(row.instrument_id)}/fundamentals`} className="ui text-fg hover:text-accent-fg hover:underline">{row.symbol}</Link></th>
            <td className="r whitespace-nowrap" title={`Exact: ${row.close} ${row.currency}`}>{formatPrice(row.close)} {row.currency}</td>
            <td className="r"><Change fraction={row.day_change} missing="No prior day" /></td>
            <td className="r"><Change fraction={row.change_3m} missing="Too short" /></td>
            <td className="r"><Change fraction={row.change_1y} missing="Too short" /></td>
            <td className="text-fg-muted"><Sparkline values={row.trend.map((close) => (close === null ? null : Number(close)))} label={`${row.symbol}: shape of the last ${row.trend.length} trading days`} width={96} /></td>
            <td className="whitespace-nowrap text-fg-muted"><time dateTime={row.day}>{dayText(row.day)}</time></td>
          </tr>
        ))}</tbody>
      </table>
    </div>
  );
}

/** What a reader has to know about these prices, under every table of them. */
export function sharePriceSource(board: { provider: string | null; invented: boolean | null }): string {
  return `Daily closes recorded from ${board.provider}${board.invented ? " (invented)" : ""}, not live prices. Splits are converted; dividends are not in the changes.`;
}

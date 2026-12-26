import React from "react";
import Link from "next/link";
import { readableTimestamp } from "../../lib/format-decimal";
import { searchHref, type SearchRow } from "../../lib/strategy-searches";
import { DataTable } from "../data-table";
import { Panel, TechnicalDetails } from "../ui/panel";
import { AddReport } from "./add-report";

export const day = (at: string): string => readableTimestamp(at)?.text.split(",")[0] ?? at;
export const whole = (value: number): string => value.toLocaleString("en-US");

function Row({ row }: { row: SearchRow }) {
  return (
    <tr data-testid="search-row">
      <th scope="row" className="whitespace-normal"><Link href={searchHref(row.campaign_hash)} className="font-semibold">{row.market}</Link>{row.data === "SYNTHETIC" ? <span className="block text-2xs font-normal text-fg-muted">Generated prices</span> : null}</th>
      <td className="whitespace-nowrap">{day(row.search.from)} to {day(row.search.to)}</td>
      <td className="num text-right">{row.hypotheses}</td>
      <td className="num text-right">{whole(row.search.variants_tried)}</td>
      <td className="num text-right">{row.candidates}</td>
      <td className="whitespace-normal">{row.uncounted ? "Used more often than counted" : row.search.use_of_this_window === 1 ? "First use" : `Use number ${row.search.use_of_this_window}`}</td>
      <td className="whitespace-nowrap">{day(row.added_at)}</td>
    </tr>
  );
}

export function SearchList({ rows }: { rows: SearchRow[] }) {
  const found = rows.filter((row) => row.candidates > 0).length;
  return (
    <div className="grid gap-4">
      {rows.length === 0 ? (
        <Panel title="No searches yet">
          <p className="ui m-0 mb-3 max-w-[70ch] text-sm text-fg-muted">A search tries many trading ideas on recorded prices and rejects those that could be luck. It runs on your computer and writes a report file. Add that file here to read what it tried and why it rejected it.</p>
          <AddReport primary />
        </Panel>
      ) : (
        <>
          <div className="flex flex-wrap items-start justify-between gap-3">
            <p className="ui m-0 max-w-[80ch] text-sm text-fg-muted" data-testid="searches-summary">{rows.length} {rows.length === 1 ? "search" : "searches"}, {found} with something worth a look. Finding nothing is a normal result: most ideas do not survive costs and luck.</p>
            <AddReport />
          </div>
          <Panel title="Searches" bodyClassName="p-0">
            <DataTable caption="Searches" captionHidden testId="searches" className="mb-0 rounded-none border-0">
              <thead><tr><th scope="col">Market</th><th scope="col">Prices searched (UTC)</th><th scope="col" className="!text-right">Ideas</th><th scope="col" className="!text-right">Versions tried</th><th scope="col" className="!text-right">Worth a look</th><th scope="col">These prices</th><th scope="col">Added (UTC)</th></tr></thead>
              <tbody>{rows.map((row) => <Row key={row.campaign_hash} row={row} />)}</tbody>
            </DataTable>
          </Panel>
        </>
      )}
      <TechnicalDetails summary="How to run a search">
        <p className="ui m-0 mb-2 max-w-[80ch] text-sm text-fg-muted">Run <code>python scripts/alpha_discovery.py run --help</code> in the project folder to see every setting. Costs and limits have no preset values. Use <code>--report report.json</code> to write the file, and one <code>--ledger</code> file for all your searches, because it counts how often prices were used. The first search with a new file also needs <code>--new-ledger</code>.</p>
      </TechnicalDetails>
      <p className="ui m-0 max-w-[90ch] text-xs text-fg-muted">The server checks that a report is complete and unchanged. It cannot check that its figures are true; running the same search again can. A search admits no strategy and nothing is traded.</p>
    </div>
  );
}

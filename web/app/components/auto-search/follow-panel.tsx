import React from "react";
import { FOLLOW_WORDS, shortName, type Followed, type FollowReport } from "../../lib/auto-search";
import { formatRatio, formatShare, readableTimestamp } from "../../lib/format-decimal";
import { marketName, POSITION_WORDS } from "../../lib/forward-tracking";
import { DataTable } from "../data-table";
import { AccountChart } from "../strategy-builder/account-chart";
import { Change } from "../ui/change";
import { Panel, StateNotice } from "../ui/panel";

const day = (value: string): string => readableTimestamp(`${value}T00:00:00Z`)?.text.split(",")[0] ?? value;

function Account({ row }: { row: Followed }) {
  if (!row.curve || row.curve.length < 2 || !row.markets) return null;
  return (
    <details className="rounded-md border border-line-subtle px-4 py-3">
      <summary className="cursor-pointer font-semibold">{shortName(row.strategy_hash)}: account and positions</summary>
      <div className="mt-3 grid gap-4">
        <AccountChart own="This strategy" note="The start is 1. Values at the end of each day; the last one includes the cost of closing."
          points={row.curve.map((point) => ({ at: point.at, strategy: formatRatio(point.own, 4) ?? point.own, hold: formatRatio(point.holding, 4) ?? point.holding }))} />
        {row.markets.length > 0 ? (
          <DataTable caption={`Positions at the end of ${day(row.through ?? row.starts_on)}`}>
            <thead><tr><th scope="col">Market</th><th scope="col">Position</th><th scope="col" className="text-right">Closed trades</th><th scope="col" className="text-right">Result</th></tr></thead>
            <tbody>{row.markets.map((item) => <tr key={item.market}><th scope="row">{marketName(item.market)}</th><td>{POSITION_WORDS[item.position]}</td><td className="num text-right">{item.trades}</td><td className="num text-right"><Change fraction={item.net_return} /></td></tr>)}</tbody>
          </DataTable>
        ) : null}
      </div>
    </details>
  );
}

/** What the best strategies do on days that did not exist when they were found. */
export function FollowPanel({ follow }: { follow: FollowReport | null }) {
  const rows = follow?.followed ?? [];
  const limit = formatShare(follow?.drawdown_limit ?? "0.10", 0);
  return (
    <Panel title="Followed on new prices" description="With virtual money. This is the test that counts.">
      <div className="grid gap-4">
        {rows.length === 0 ? (
          <StateNotice title="Nothing is followed yet">From {day(follow?.first_day ?? "2027-01-01")} on, the search fixes one strategy each month: the best of its list that never fell by {limit} or more in the past. It then follows it by itself.</StateNotice>
        ) : (
          <>
            <DataTable caption="Fixed strategies" testId="follow-list">
              <thead><tr><th scope="col">Strategy</th><th scope="col">State</th><th scope="col">From</th><th scope="col">Until</th><th scope="col" className="text-right">Result after costs</th><th scope="col" className="text-right">Buy and hold</th><th scope="col" className="text-right">Deepest fall</th><th scope="col">Judged after</th></tr></thead>
              <tbody>{rows.map((row) => (
                <tr key={row.strategy_hash}>
                  <th scope="row">{shortName(row.strategy_hash)}</th><td>{FOLLOW_WORDS[row.state]}</td><td className="whitespace-nowrap">{day(row.starts_on)}</td><td className="whitespace-nowrap">{row.through ? day(row.through) : "None"}</td>
                  <td className="num text-right"><Change fraction={row.net_return ?? null} /></td><td className="num text-right"><Change fraction={row.holding ?? null} /></td><td className="num text-right">{formatShare(row.max_drawdown) ?? "None"}</td><td className="whitespace-nowrap">{day(row.judged_after)}</td>
                </tr>))}</tbody>
            </DataTable>
            <div className="grid gap-2">{rows.map((row) => <Account key={row.strategy_hash} row={row} />)}</div>
          </>
        )}
        <ul className="ui m-0 grid max-w-[75ch] gap-2 pl-5 text-sm text-fg-muted">
          <li>Rules, costs and dates are stored when a strategy is fixed and never change.</li>
          <li>A strategy is ended as soon as its account falls by {limit} from its high.</li>
          <li>The others are judged once, after two years. A good start proves nothing.</li>
          <li>At most {follow?.places ?? 5} are followed at the same time. No order is placed.</li>
        </ul>
      </div>
    </Panel>
  );
}
